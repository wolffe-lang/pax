#!/usr/bin/env python3
"""Offline controls for KLOG-FULLSCREEN-565's judge; no helper, compiler or guest executes.
The overlay that was pax#565 is a FAIL by name; PASS needs the owned screen unchanged and the
child's exit line in the kernel's ring."""
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

judge=runpy.run_path(str(Path(__file__).with_name('ownership.py')))['classify']
base=dict(setup_ok=True,before=b'ideal',after=b'ideal',ideal=b'ideal',overlay=b'overlay',between=b'child-line',kernel_line=b'child-line',in_ring=True)
fail=0
for name,change,kind,rc,raw in [
 ('owned-screen-unchanged',{},'PASS',0,0),
 ('the-565-overlay',{'after':b'overlay'},'FAIL',1,1),
 ('not-in-the-ring',{'in_ring':False},'FAIL',1,0),
 ('changed-signature',{'after':b'other'},'FAIL',1,1),
 ('missing-evidence',{'after':None},'FAIL',1,None),
 ('bad-setup',{'setup_ok':False},'FAIL',1,0),
 ('wrong-before',{'before':b'other'},'FAIL',1,0),
 ('extra-output',{'between':b'child-line plus extra'},'FAIL',1,0)]:
 result=judge(dict(base,**change));ok=(result['kind'],result['suite_exit'],result['raw_exit'])==(kind,rc,raw)
 print(('PASS ' if ok else 'FAIL ')+'ownership-fixture-'+name+('' if ok else ' '+repr(result)))
 fail+=not ok
# Exercise the complete receipt/pixel parser and CLI for every outcome.
root=Path(__file__).resolve().parents[2]
module=runpy.run_path(str(Path(__file__).with_name('ownership.py')))
ref=runpy.run_path(str(root/'tools/screen-ref'));glyphs=ref['font_glyphs']()
for kind,want,raw,label in [('pass',0,'0','PASS'),('overlay',1,'1','FAIL'),('changed',1,'1','FAIL'),('missing',1,'75','FAIL'),('no-ring',1,'0','FAIL')]:
 with tempfile.TemporaryDirectory(prefix='ownership-fixture-') as d:
  out=Path(d)
  data=(b'PAX: the console\r\nKLOG-CMDLINE \r\nKLOG-PRINTK 8 4 1 7\r\n'
        b'KLOG-META parent=11 child=12 rows=50 cols=160\r\n'+module['PAINT'])
  before=len(data);line=b'user: klog-own pid 12 exit_group 0 after 2 runs\r\n';data+=line;after=len(data)
  data+=(b'\x1b[?1049l\r\nKLOG-DONE child=12 status=0\r\n'
         b'user: klog-own pid 11 exit_group 0 after 5 runs\r\n'
         b'run 2: /bin/dmesg -r -t\r\n')
  if kind!='no-ring':data+=b'<6>user: klog-own pid 12 exit_group 0 after 2 runs\r\n'
  data+=b'PAX: init /bin/as ended with status 0; nothing left to run\r\n'
  (out/'serial.log').write_bytes(data);(out/'dumps.txt').write_text(f'before {before}\nafter {after}\n')
  t=ref['Term'](160,50)
  for b in module['PAINT']:t.feed(b)
  ideal=bytes(ref['render'](t,glyphs,1280,800))
  for b in line:t.feed(b)
  overlay=bytes(ref['render'](t,glyphs,1280,800))
  (out/'before.ppm').write_bytes(b'P6\n1280 800\n255\n'+ideal)
  pixels=overlay if kind=='overlay' else ideal
  if kind=='changed':pixels=pixels[:-1]+bytes([pixels[-1]^255])
  if kind!='missing':(out/'after.ppm').write_bytes(b'P6\n1280 800\n255\n'+pixels)
  p=subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('ownership.py')),str(out/'serial.log'),str(out)],capture_output=True,text=True)
  ok=p.returncode==want and p.stdout.startswith(label+' KLOG-FULLSCREEN-565 ') and (out/'ownership.actual.exit').read_text().strip()==raw
  print(('PASS ' if ok else 'FAIL ')+'ownership-pipeline-'+kind+('' if ok else ' '+p.stdout.strip()+' '+p.stderr.strip()[-300:]));fail+=not ok
raise SystemExit(int(bool(fail)))
