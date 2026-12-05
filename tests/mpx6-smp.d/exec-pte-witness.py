#!/usr/bin/env python3
"""Off-lock exec evidence counts checked private PTE work, not cleanup guards."""
import pathlib,re,sys

def judge(s):
 bodies={name:m[1] for name in ('at_build','at_table') if (m:=re.search(r'^pub fn '+name+r'\([^\n]*\n(.*?)^}',s,re.M|re.S))}
 if set(bodies)!={'at_build','at_table'}:return True
 table=re.sub(r'\s+','',bodies['at_table'])
 required='ifpending{add(own(c,BUILD_CHECKS),1)if!build_held(c,word,pml4)||!kernel_owned(c)&&rd(own(c,MMN))!=1{build_error(c,word,pml4)}elseif!kernel_owned(c){add(own(c,BUILD_OFF),1)}return}'
 # The loaded-root test reads this processor's actual CR3: kernel/tlb keeps LOADED_CR3 only once application
 # processors exist, so at one processor that record never names the live space.
 loaded='if other == 0 && loaded_root() != pml4' in bodies['at_table'] and 'LOADED_CR3' not in s and re.search(r'^fn loaded_root\(\) -> u64 \{[^}]*pax_cr3\(\)',s,re.M)
 return 'BUILD_OFF' in bodies['at_build'] or required not in table or not loaded

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:
  block='if pending { add(own(c, BUILD_CHECKS), 1) if !build_held(c, word, pml4) || !kernel_owned(c) && rd(own(c, MMN)) != 1 { build_error(c, word, pml4) } else if !kernel_owned(c) { add(own(c, BUILD_OFF), 1) } return }'
  good='fn loaded_root() -> u64 { unsafe { pax_cr3() } & ROOT }\npub fn at_build() {\n check()\n}\npub fn at_table() {\n'+block+'\n if other == 0 && loaded_root() != pml4 { }\n}\n';assert not judge(good)
  for old,new in (('loaded_root() != pml4','percpu.get(percpu.mine(), percpu.LOADED_CR3) != pml4'),('pax_cr3()','percpu.get(percpu.mine(), percpu.LOADED_CR3)')):assert judge(good.replace(old,new,1)),old
  for old,new in (('check()','add(own(c, BUILD_OFF), 1)'),('else if !kernel_owned(c)','else'),('rd(own(c, MMN)) != 1','false'),('!build_held(c, word, pml4)','false')):assert judge(good.replace(old,new,1))
  assert judge('');print('PASS MM-EXEC-PTE-WITNESS-SELFTEST: synthetic green and seven negative controls');sys.exit(0)
 root=pathlib.Path(sys.argv[1]);bad=judge((root/'tests/mpx6-smp.d/lockled.lu').read_text());print(('FAIL' if bad else 'PASS')+' MM-EXEC-PTE-WITNESS: off counter requires a checked pending-root PTE operation with its sole private word; the loaded-root test reads the actual CR3');sys.exit(1 if bad else 0)
