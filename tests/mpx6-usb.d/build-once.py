#!/usr/bin/env python3
"""The USB matrix builds each kernel/tier once, but still boots every leg."""
import collections
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[2]
# The invariant boot's fixture prints as many PASS USB lines as tests/mpx6-usbcheck counts (its rows and the closing
# `PASS USB invariants`), read from that script, so a new invariant there cannot leave this check behind.
count=re.search(r'= (\d+) \] \|\| die "USB invariant row missing"',(root/'tests/mpx6-usbcheck').read_text())
assert count, 'tests/mpx6-usbcheck no longer counts its PASS USB lines as this check reads them'
with tempfile.TemporaryDirectory(prefix='pax-usb-build-once-',dir=os.environ.get('TMPDIR')) as tmp:
    tree=Path(tmp)
    for d in ('tests','tests/mpx6-usb.d','tools','notes/px74'):
        (tree/d).mkdir(parents=True)
    for name in ('mpx6-usb','mpx6-usbcheck'):
        shutil.copy2(root/'tests'/name,tree/'tests'/name)
    (tree/'notes/px74/linux.rows').write_text('reference\n')
    (tree/'tools/lib.sh').write_text('PAX_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)\n'
        'die() { echo "$*" >&2; exit 2; }\n')
    helper='''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
name=Path(sys.argv[0]).name; args=sys.argv[1:]
with open(os.environ['CALLS'],'a') as f: f.write(json.dumps([name,args])+'\\n')
if name=='build-kernel':
    entry=Path(args[args.index('--src')+1]).stem
    if os.environ.get('BREAK')=='1' and '--release' in args: sys.exit(23)
    out=Path(args[-1]); out.mkdir(parents=True,exist_ok=True)
    (out/(entry+'.elf')).write_text('ELF fixture')
elif name=='mkimage':
    out=Path(args[-1]); out.parent.mkdir(parents=True,exist_ok=True); out.write_text('ISO fixture')
elif name=='mkinitramfs':
    Path(args[0]).write_text('CPIO fixture')
elif name=='qemu-run':
    out=Path(args[args.index('--serial')+1]); out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(''.join('PASS USB row%d\\n'%i for i in range(int(os.environ['USB_ROWS'])-1))+'PASS USB invariants\\n')
    sys.exit(33)
'''
    for name in ('build-kernel','mkimage','mkinitramfs','fetch-limine','qemu-run','usb-session','mouse-session',
                 'hotplug-session','refusal-session','mkmount'):
        p=tree/'tools'/name; p.write_text(helper); p.chmod(0o755)
    # px109: the mouse judge's selftest runs before each mouse session;
    # px120: the hot-plug judge's before each hot-plug session.
    for name in ('mouse-judge-selftest','hotplug-judge-selftest','typematic-judge-selftest','typematic-session',
                 'arrival.py','probe-keyboard.py','storage-commands.py','pull-hosted.py','mouse-memory.py'):
        p=tree/'tests/mpx6-usb.d'/name; p.write_text(helper); p.chmod(0o755)
    (tree/'tests/mpx6-usb.d/quiet-refusal').write_text(
        '#!/bin/sh\nexec "$(dirname "$0")/../../tools/refusal-session" "$@"\n')
    # The C compiler is a fixture too: no executable under test is produced.
    (tree/'tools/cc').write_text('#!/bin/sh\nexit 0\n'); (tree/'tools/cc').chmod(0o755)
    calls=tree/'calls.jsonl'
    env=dict(os.environ,PAX_BUILD=str(tree/'build'),CALLS=str(calls),USB_ROWS=count[1],
             PATH=str(tree/'tools')+':'+os.environ['PATH'])
    result=subprocess.run([str(tree/'tests/mpx6-usb')],env=env,capture_output=True,text=True,timeout=30)
    assert result.returncode==0,(result.stdout,result.stderr)
    records=[__import__('json').loads(x) for x in calls.read_text().splitlines()]
    builds=collections.Counter((Path(a[a.index('--src')+1]).stem,'release' if '--release' in a else 'native')
                               for n,a in records if n=='build-kernel')
    expected=collections.Counter({(k,t):1 for k in ('kmain_usbcheck','kmain_console') for t in ('native','release')})
    assert builds==expected, f'kernel builds {dict(builds)}, expected {dict(expected)}'
    assert sum(n=='qemu-run' for n,a in records)==4, 'invariant boots were dropped'
    assert sum(n=='usb-session' for n,a in records)==12, 'topology/firmware/tier sessions were dropped'
    sessions=collections.Counter((Path(a[a.index('--image')+1]).parent.name,
        a[a.index('--firmware')+1],a[a.index('--topology')+1]) for n,a in records if n=='usb-session')
    assert sessions==collections.Counter({(t,f,p):1 for t in ('native','release')
        for f in ('bios','uefi') for p in ('root','hub','nested')}), 'matrix legs were duplicated or dropped'
    # px109: one mouse session a tier and firmware, on that tier's image.
    mice=collections.Counter((Path(a[a.index('--image')+1]).parent.name,a[a.index('--firmware')+1])
        for n,a in records if n=='mouse-session')
    assert mice==collections.Counter({(t,f):1 for t in ('native','release') for f in ('bios','uefi')}), \
        f'mouse sessions {dict(mice)}, expected one a tier and firmware'
    assert all(Path(a[a.index('--image')+1]).name=='mouse.iso' for n,a in records if n=='mouse-session'), 'mouse session image'
    assert sum(n=='mouse-judge-selftest' for n,a in records)==4, 'the mouse judge selftest was dropped'
    # pax#1132: the mouse's memory rows, once a tier and firmware, on that tier's kernel.
    memory=[a for n,a in records if n=='mouse-memory.py' and a!=['--selftest']]
    assert collections.Counter((Path(a[0]).parent.name,Path(a[0]).name,a[a.index('--firmware')+1]) for a in memory)== \
        collections.Counter({(t,'kmain_console.elf',f):1 for t in ('native','release') for f in ('bios','uefi')}), memory
    assert sum(n=='mouse-memory.py' and a==['--selftest'] for n,a in records)==4, 'the mouse memory judge selftest was dropped'
    # px120: one hot-plug session a tier and firmware, on that tier's image.
    hot=collections.Counter((Path(a[a.index('--image')+1]).parent.name,a[a.index('--firmware')+1])
        for n,a in records if n=='hotplug-session')
    assert hot==collections.Counter({(t,f):1 for t in ('native','release') for f in ('bios','uefi')}), \
        f'hot-plug sessions {dict(hot)}, expected one a tier and firmware'
    assert all(Path(a[a.index('--image')+1]).name=='hotplug.iso' for n,a in records if n=='hotplug-session'), 'hot-plug session image'
    assert sum(n=='hotplug-judge-selftest' for n,a in records)==4, 'the hot-plug judge selftest was dropped'
    refusal=collections.Counter((a[a.index('--tier')+1],a[a.index('--firmware')+1])
        for n,a in records if n=='refusal-session')
    assert refusal==collections.Counter({(t,f):1 for t in ('native','release') for f in ('bios','uefi')}), \
        f'refusal sessions {dict(refusal)}, expected one a tier and firmware'
    assert all(Path(a[a.index('--kernel')+1]).name=='kmain_console.elf' and
        Path(a[a.index('--kernel')+1]).parent.name==a[a.index('--tier')+1]
        for n,a in records if n=='refusal-session'), 'refusal session must reuse the matching kernel'
    typematic=collections.Counter((Path(a[a.index('--image')+1]).parent.name,
        a[a.index('--firmware')+1],a[a.index('--keyboard')+1]) for n,a in records if n=='typematic-session')
    assert typematic==collections.Counter({(t,f,k):1 for t in ('native','release')
        for f in ('bios','uefi') for k in ('usb','ps2')}), 'typematic matrix legs were duplicated or dropped'
    assert sum(n=='typematic-judge-selftest' for n,a in records)==4, 'the typematic judge selftest was dropped'
    storage=collections.Counter({(t,f):1 for t in ('native','release') for f in ('bios','uefi')})
    for script in ('arrival.py','probe-keyboard.py','storage-commands.py'):
        runs=[a for n,a in records if n==script and a!=['--selftest']]
        assert collections.Counter((Path(a[0]).parent.name,a[a.index('--firmware')+1]) for a in runs)==storage, script
        assert all(Path(a[0]).name=='kmain_console.elf' for a in runs), script
        if script=='storage-commands.py':
            assert all(a[a.index('--only')+1:]==['M10-usb','M13-pull'] for a in runs), script
    assert sum(n=='probe-keyboard.py' and a==['--selftest'] for n,a in records)==4
    # pax#921: the pull fix's hosted groups once a job, on the native BIOS leg's own kernel
    pulls=[a for n,a in records if n=='pull-hosted.py' and a!=['--selftest']]
    assert [(Path(a[a.index('--kernel')+1]).parent.name,Path(a[a.index('--kernel')+1]).name,
             a[a.index('--firmware')+1]) for a in pulls]==[('native','kmain_console.elf','bios')], pulls
    assert sum(n=='pull-hosted.py' and a==['--selftest'] for n,a in records)==1, 'the pull groups selftest'
    assert sum(n=='mkmount' for n,a in records)==2, 'one command pair per tier'
    print('PASS USB build-once: arrival, typing during probe and live mount commands on all four legs')
    print('PASS USB build-once: four builds, four invariant boots, twelve keyboard, four mouse, four hot-plug, four refusal and eight typematic sessions')
    print('PASS USB build-once: the pull fix\'s hosted groups once, on the native BIOS leg')
    bundle=tree/'build/mpx6-usb/native'
    (bundle/'invariants/tier.txt').write_text('release\n')
    result=subprocess.run([str(tree/'tests/mpx6-usb'),'--tier','native','--firmware','uefi','--images',str(bundle)],
                          env=env,capture_output=True,text=True,timeout=30)
    assert result.returncode!=0 and 'tier mismatch' in result.stderr, result.stderr
    print('PASS USB build-once: a cached kernel from the wrong tier is refused')
    result=subprocess.run([str(tree/'tests/mpx6-usb')],env=dict(env,BREAK='1'),capture_output=True,text=True,timeout=30)
    assert result.returncode!=0, 'a failed release build passed'
    print('PASS USB build-once: build failures propagate')
