#!/usr/bin/env python3
"""Exercise real producer argv/status flow against explicit non-engine stand-ins."""
from pathlib import Path
import json,os,shlex,shutil,subprocess,tempfile
HERE=Path(__file__).resolve().parent
BASH=shutil.which('bash');SH=shutil.which('sh') or BASH
TOOLS={name:shutil.which(name) for name in ['dirname','mkdir','cp']}
assert BASH and SH and all(TOOLS.values()),'producer controls need declared host tools'
with tempfile.TemporaryDirectory() as d:
 root=Path(d)/'repo';(root/'tests/mpx5-den.d').mkdir(parents=True);(root/'tools').mkdir();bin=Path(d)/'bin';bin.mkdir();home=Path(d)/'home';home.mkdir()
 for f in ['contract-pax','contract-linux']:shutil.copyfile(HERE/f,root/'tests/mpx5-den.d'/f)
 (root/'tools/lib.sh').write_text('PAX_ROOT='+shlex.quote(str(root))+'\ndie() { printf "%s\\n" "$*" >&2; exit 2; }\n')
 stub='''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
with open(os.environ['LOG'],'a') as f:f.write(json.dumps([Path(sys.argv[0]).name,sys.argv[1:]])+'\\n')
name=Path(sys.argv[0]).name
if name=='qemu-halt':
 Path(sys.argv[sys.argv.index('--serial')+1]).write_text('stand-in serial\\n')
 raise SystemExit(int(os.environ.get('STUB_BOOT_RC','0')))
if name=='python3':raise SystemExit(int(os.environ.get('STUB_ROWS_RC','0')))
if name=='e2fs':raise SystemExit(int(os.environ.get('STUB_FSCK_RC','0')))
if name=='linux-tree':
 p=Path(sys.argv[sys.argv.index('--')-1]);p.write_text('stand-in tty\\n');p.with_name(p.name+'.rc').write_text('0\\n')
raise SystemExit(0)
'''
 # Use the actual interpreter in the shebang, never recurse through the stand-in.
 import sys
 stub=stub.replace('#!/usr/bin/env python3','#!'+sys.executable)
 for f in [root/'tools/qemu-halt',root/'tools/linux-tree',root/'tools/e2fs',bin/'python3']:f.write_text(stub);f.chmod(0o755)
 images=Path(d)/'images';images.mkdir();(images/'home.img').write_bytes(b'fresh image fixture')
 for name,target in TOOLS.items():(bin/name).symlink_to(target)
 env={'PATH':str(bin),'HOME':str(home),'SHELL':SH,'TMPDIR':d,'PAX_BUILD':str(Path(d)/'build'),'LOG':str(Path(d)/'calls')}
 try:subprocess.run(['bash','-c',':'],env=env,capture_output=True,text=True)
 except FileNotFoundError:print('PASS den-producer-stripped-PATH-rejects-bare-bash')
 else:raise AssertionError('producer fixture unexpectedly found bare bash')
 for boot,rows,fsck,want in [('0','0','0',0),('1','0','0',1),('0','1','0',1),('0','0','4',75),('0','1','4',75)]:
  log=Path(env['LOG']);log.unlink(missing_ok=True);out=Path(d)/('pax'+boot+rows+fsck)
  x=subprocess.run([BASH,str(root/'tests/mpx5-den.d/contract-pax'),str(images),'native','bios','minimal',str(out)],env=dict(env,STUB_BOOT_RC=boot,STUB_ROWS_RC=rows,STUB_FSCK_RC=fsck),capture_output=True,text=True)
  assert x.returncode==want,(boot,rows,fsck,x.returncode,x.stdout,x.stderr)
  calls=[json.loads(l) for l in log.read_text().splitlines()];q=next(a for n,a in calls if n=='qemu-halt')
  assert str(images/'native/contract-minimal.iso') in q and str(images/'native/kmain_console.elf') in q and (out/'home.img').read_bytes()==b'fresh image fixture'
  if boot=='0':
   assert any(n=='e2fs' for n,a in calls),'semantic failure hid disk guard'
   assert (out/'disk-fsck.actual.exit').read_text()==fsck+'\n'
  else:assert not (out/'disk-fsck.actual.exit').exists(),'failed boot must not fabricate a disk pass'
  print('PASS den-producer-pax-boot'+boot+'-rows'+rows+'-fsck'+fsck)
 log=Path(env['LOG']);log.unlink();out=Path(d)/'linux'
 x=subprocess.run([BASH,str(root/'tests/mpx5-den.d/contract-linux'),str(images),'standard',str(out)],env=env,capture_output=True,text=True);assert x.returncode==0,x.stderr
 calls=[json.loads(l) for l in log.read_text().splitlines()];tree=[a for n,a in calls if n=='linux-tree'];assert len(tree)==2 and all(str(images/'contract-standard-root') in a for a in tree)
 routes=[a for n,a in calls if n=='python3'];assert [a[-1] for a in routes]==['0','1000']
 print('PASS den-producer-host-Linux-two-roles')
