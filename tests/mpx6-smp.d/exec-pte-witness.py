#!/usr/bin/env python3
"""Off-lock exec evidence counts checked private PTE work, not cleanup guards."""
import pathlib,re,sys

def judge(s):
 bodies={name:m[1] for name in ('at_build','at_table') if (m:=re.search(r'^pub fn '+name+r'\([^\n]*\n(.*?)^}',s,re.M|re.S))}
 if set(bodies)!={'at_build','at_table'}:return True
 table=re.sub(r'\s+','',bodies['at_table'])
 required='ifpending{add(own(c,BUILD_CHECKS),1)if!build_held(c,word,pml4)||!kernel_owned(c)&&rd(own(c,MMN))!=1{build_error(c,word,pml4)}elseif!kernel_owned(c){add(own(c,BUILD_OFF),1)}return}'
 return 'BUILD_OFF' in bodies['at_build'] or required not in table

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:
  block='if pending { add(own(c, BUILD_CHECKS), 1) if !build_held(c, word, pml4) || !kernel_owned(c) && rd(own(c, MMN)) != 1 { build_error(c, word, pml4) } else if !kernel_owned(c) { add(own(c, BUILD_OFF), 1) } return }'
  good='pub fn at_build() {\n check()\n}\npub fn at_table() {\n'+block+'\n}\n';assert not judge(good)
  for old,new in (('check()','add(own(c, BUILD_OFF), 1)'),('else if !kernel_owned(c)','else'),('rd(own(c, MMN)) != 1','false'),('!build_held(c, word, pml4)','false')):assert judge(good.replace(old,new,1))
  assert judge('');print('PASS MM-EXEC-PTE-WITNESS-SELFTEST: synthetic green and five negative controls');sys.exit(0)
 root=pathlib.Path(sys.argv[1]);bad=judge((root/'tests/mpx6-smp.d/lockled.lu').read_text());print(('FAIL' if bad else 'PASS')+' MM-EXEC-PTE-WITNESS: off counter requires a checked pending-root PTE operation with its sole private word');sys.exit(1 if bad else 0)
