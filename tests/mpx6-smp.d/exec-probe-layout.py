#!/usr/bin/env python3
"""Bind runtime evidence to two file-selected hard tags and real suite boots."""
import pathlib,re,sys
MARKS={'EX_RESET':'0x5105ce00','EX_ARM_A':'0x5105ce01','EX_ARM_B':'0x5105ce02','EX_ARM_DEATH':'0x5105ce03','EX_RELEASE_DEATH':'0x5105ce04','EX_RELEASE_PAIR':'0x5105ce05','EX_FAIL_BASE':'0x5105ce20'}

def judge(target,probe,driver,main,words):
 why=[]
 for value in ('EX_TAG != 65 && EX_TAG != 66','/bin/smpexeca','/bin/smpexecb','AT_EXECFN','EX_TAG == 65','EX_TAG - 65','EX_SIG=AAAAAAAAAAAAAAAA','EX_SIG=BBBBBBBBBBBBBBBB'):
  if value not in target:why.append('missing immutable target rule '+value)
 for token in ('ex_ordinary(0)','ex_ordinary(1)','ex_pair()','ex_death()','ex_alloc_failures()','EX_RELEASE_PAIR','SMP-EXEC pair gate entered','memfree_kb()','O_CLOEXEC','EX_FAIL_BASE + i','ex_big[70000]'):
  if token not in probe:why.append('missing runtime case '+token)
 for name,value in MARKS.items():
  if not re.search(r'^#define '+name+r' '+value+r'ul\b',probe,re.M) or not re.search(r'^const '+name+r': u64 = '+value+r'\b',words,re.M):why.append('mark drift '+name)
 for token in ('-DEX_TAG=65','-DEX_TAG=66','tests/mpx6-smp.d/execsig.c','/bin/smpexeca=','/bin/smpexecb=','--kind execspace --smp "$n" --lockled'):
  if token not in driver:why.append('missing real build/boot '+token)
 if '#include "exec-probe.h"' not in main or 'row_execspace();' not in main:why.append('guest dispatch not bound')
 # `asked` says a kind left out as NOT-RUN with its firmware, so it is called only where the boot loop binds one; the
 # targets' build and the execspace image are selected before that loop, silently (a take whose kinds leave execspace
 # out otherwise stops there under set -u, before any boot)
 code='\n'.join(l for l in driver.split('\n') if not l.lstrip().startswith('#'))
 loop=code.find('for fw in $firmware; do')
 early=re.findall(r'(?:^|[\s;!(])asked ([a-z][\w-]*)',code[:loop] if loop>=0 else '',re.M)
 if loop<0:why.append('no boot loop over the firmwares')
 elif early:why.append('a kind asked before the boot loop binds the firmware its NOT-RUN line names: '+', '.join(early))
 if len('/bin/smpexeca')!=len('/bin/smpexecb'):why.append('target paths differ in length')
 return why

def selftest():
 target='\n'.join(('EX_TAG != 65 && EX_TAG != 66','/bin/smpexeca','/bin/smpexecb','AT_EXECFN','EX_TAG == 65','EX_TAG - 65','EX_SIG=AAAAAAAAAAAAAAAA','EX_SIG=BBBBBBBBBBBBBBBB'))
 probe='\n'.join(('ex_ordinary(0)','ex_ordinary(1)','ex_pair()','ex_death()','ex_alloc_failures()','EX_RELEASE_PAIR','SMP-EXEC pair gate entered','memfree_kb()','O_CLOEXEC','EX_FAIL_BASE + i','ex_big[70000]'))+'\n'+'\n'.join('#define '+k+' '+v+'ul' for k,v in MARKS.items())
 words='\n'.join('const '+k+': u64 = '+v for k,v in MARKS.items())
 driver='-DEX_TAG=65 -DEX_TAG=66 tests/mpx6-smp.d/execsig.c /bin/smpexeca= /bin/smpexecb=\n# the end asked while another process unmaps\nif wants execspace; then\n    for fw in $firmware; do\n        if asked execspace; then --kind execspace --smp "$n" --lockled';main='#include "exec-probe.h"\nrow_execspace();'
 assert not judge(target,probe,driver,main,words)
 for n,text in enumerate((target,probe,driver,main,words)):
  args=[target,probe,driver,main,words];args[n]='';assert judge(*args)
 for token in ('-DEX_TAG=65','-DEX_TAG=66','/bin/smpexecb='):
  assert judge(target,probe,driver.replace(token,'missing'),main,words)
 # the execspace build selected by `asked` before the firmware loop: red, by the kind; no loop at all: red
 assert any('asked before the boot loop' in w and 'execspace' in w for w in judge(target,probe,driver.replace('if wants execspace','if asked execspace',1),main,words))
 assert any('asked before the boot loop' in w for w in judge(target,probe,driver.replace('if wants execspace','! asked memory ||',1),main,words))
 assert judge(target,probe,driver.replace('for fw in $firmware; do','for f in $firmware; do'),main,words)
 print('PASS EXEC-PROBE-LAYOUT-SELFTEST: two immutable binaries, marks, allocation canaries and real boot bindings; eight negative controls; a kind asked before the firmware loop, twice, and no loop')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 r=pathlib.Path(sys.argv[1]);paths=('tests/mpx6-smp.d/execsig.c','tests/mpx6-smp.d/exec-probe.h','tests/mpx6-smp','tests/mpx6-smp.d/probe.c','tests/mpx6-smp.d/testwords.lu');why=judge(*((r/p).read_text() if (r/p).is_file() else '' for p in paths))
 print(('FAIL' if why else 'PASS')+' EXEC-PROBE-LAYOUT: '+('; '.join(why) if why else 'distinct compile-time tags, bounded forcing/canaries, exact marks and real test-image boots'));sys.exit(bool(why))
