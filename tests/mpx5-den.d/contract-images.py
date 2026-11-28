#!/usr/bin/env python3
"""Stage isolated standard/minimal contract roots from verified den images."""
from pathlib import Path
import os,shutil,stat,subprocess,sys
ROOT=Path(__file__).resolve().parents[2]
images=Path(sys.argv[1]).resolve();assert (images/'den/den').is_file() and (images/'root').is_dir()
subprocess.run(['bash',str(ROOT/'user/den-witness/build'),str(images/'contract-bin')],check=True)
seeds=images/'contract-seeds'
subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('contract-seed.py')),str(seeds)],check=True)
for profile in ('standard','minimal'):
 tree=images/('contract-'+profile+'-root');assert not tree.exists()
 shutil.copytree(images/'root',tree,symlinks=True)
 shutil.copytree(seeds,tree/'etc/den-fixtures')
 shutil.copyfile(images/'contract-bin/den-witness',tree/'bin/den-witness');(tree/'bin/den-witness').chmod(0o755)
 for tool in ('cp','chmod'):
  shutil.copyfile(images/'bore'/tool,tree/'bin'/tool);(tree/'bin'/tool).chmod(0o755)
 shutil.copyfile(Path(__file__).with_name('contract-cases.sh'),tree/'etc/den-contract.sh');(tree/'etc/den-contract.sh').chmod(0o644)
 if profile=='minimal':
  (tree/'etc/localtime').unlink(missing_ok=True)
  zones=tree/'usr/share/zoneinfo'
  if zones.exists():shutil.rmtree(zones)
 args=[]
 for path in sorted(tree.rglob('*')):
  relative='/'+str(path.relative_to(tree));st=path.lstat();mode=stat.S_IMODE(st.st_mode);owner=':1000:1000' if relative=='/home/pax' else ''
  if stat.S_ISLNK(st.st_mode):args.append(relative+'->'+os.readlink(path))
  elif path.is_dir():args.append(relative+'/:{:o}'.format(0o1777 if relative=='/tmp' else mode)+owner)
  elif path.is_file():args.append(relative+'='+str(path)+':{:o}'.format(mode))
  else:raise AssertionError('unexpected special staging input '+str(path))
 archive=images/('contract-'+profile+'.cpio')
 with (images/('contract-'+profile+'.initramfs.txt')).open('w') as log:
  subprocess.run([sys.executable,'-I',str(ROOT/'tools/mkinitramfs'),str(archive),*args],stdout=log,check=True)
 for tier in ('native','release'):
  elf=images/tier/'kmain_console.elf'
  if not elf.exists():continue
  with (images/tier/('contract-'+profile+'.image.log')).open('w') as log:
   subprocess.run(['bash',str(ROOT/'tools/mkimage'),'--conf',str(ROOT/'boot/limine-initramfs.conf'),'--add',str(archive),'initramfs.cpio',str(elf),str(images/tier/('contract-'+profile+'.iso'))],stdout=log,check=True)
 print('prepared '+profile+' contract root (test helper only; no distribution change)',flush=True)
