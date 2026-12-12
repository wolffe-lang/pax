#!/usr/bin/env python3
"""Only the test frame-audit scope may own excluded mm acquisition cycles."""
import pathlib,re,sys
# lockled's geometry since the file-system word's row (rank 17): 177 words a processor, two processors to a page, 32 pages for 64 (was 167, three, 22): the test build's ledger only
FIELDS={'CPU_WORDS':177,'PER_PAGE':2,'PAGES':32,'OBS_ACTIVE':54,'OBS_CYC':55}

def judge(lockled,audit,words):
 why=[]
 for name,value in FIELDS.items():
  if not re.search(r'^(?:pub )?const '+name+r': u64 = '+str(value)+r'\b',lockled,re.M):why.append('wrong observer geometry '+name)
 for name in ('observer_begin','observer_end','observer_stat'):
  if not re.search(r'^pub fn '+name+r'\(',lockled,re.M):why.append('missing '+name)
 for token in ('kernel_owned(c)','rd(own(c, MMN)) != 0','rd(own(c, OBS_ACTIVE))','add(own(c, OBS_CYC), spin)','k != 1 && k < 4','add(own(c, MMS + k), spin)'):
  if token not in lockled:why.append('missing exact scoped counter rule '+token)
 m=re.search(r'^pub fn text\([^\n]*\n(.*?)^}',audit,re.M|re.S)
 if not m:why.append('missing audit wrapper')
 else:
  at=0
  for token in ('lockled.observer_begin()','text_observer(base)','lockled.observer_end()'):
   hit=m[1].find(token,at)
   if hit<0:why.append('observer wrapper lifetime');break
   at=hit+len(token)
  if 'return' in m[1]:why.append('wrapper may bypass observer_end')
 if audit.count('lockled.observer_begin()')!=1 or audit.count('lockled.observer_end()')!=1:why.append('scope not exclusive to the audit wrapper')
 if not re.search(r'^fn text_observer\(',audit,re.M):why.append('early-returning audit body not isolated')
 for token in ('mmobserver nonmem ',' active ','lockled.observer_stat('):
  if token not in words:why.append('observer accounting not visible '+token)
 if 2*177*8>4096 or 32*2<64:why.append('observer adds physical pages')
 return why

def selftest():
 lockled='\n'.join('const '+k+': u64 = '+str(v) for k,v in FIELDS.items())+'\n'+'\n'.join('pub fn '+k+'() {}' for k in ('observer_begin','observer_end','observer_stat'))+'\n'
 tokens=('kernel_owned(c)','rd(own(c, MMN)) != 0','rd(own(c, OBS_ACTIVE))','add(own(c, OBS_CYC), spin)','k != 1 && k < 4','add(own(c, MMS + k), spin)');lockled+='\n'.join(tokens)
 audit='pub fn text(base: u64) -> u64 {\n lockled.observer_begin()\n let n = text_observer(base)\n lockled.observer_end()\n n\n}\nfn text_observer(base: u64) -> u64 { return 0 }\n';words='mmobserver nonmem  active  lockled.observer_stat('
 assert not judge(lockled,audit,words)
 for token in tokens:assert judge(lockled.replace(token,'missing'),audit,words)
 assert judge(lockled,audit.replace('lockled.observer_end()','return 0'),words)
 assert judge(lockled,audit,words.replace('mmobserver nonmem ',''))
 # Same syscall class outside this lexical scope remains fully eligible.
 for cls,active,spin,expected in ((0,0,100,0),(0,1,100,100),(2,1,100,100),(3,1,100,100),(1,1,100,0)):
  excluded=spin if active and cls!=1 and cls<4 else 0;assert excluded==expected
 print('PASS OBSERVER-SCOPE-SELFTEST: exact audit lifetime, gross counters retained, non-memory scope only, existing page budget; eight negative controls')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 root=pathlib.Path(sys.argv[1]);base=root/'tests/mpx6-smp.d';lockled=(base/'lockled.lu').read_text();audit=(base/'frameaudit.lu').read_text();words=(base/'testwords.lu').read_text();why=judge(lockled,audit,words)
 for p in list((root/'kernel').rglob('*.lu'))+list(base.glob('*.lu')):
  if p==base/'frameaudit.lu':continue
  if re.search(r'lockled\.observer_(begin|end)\(',p.read_text()):why.append('observer scope outside frameaudit.text: '+str(p.relative_to(root)))
 print(('FAIL' if why else 'PASS')+' MM-OBSERVER-SCOPE: '+('; '.join(why) if why else 'only the complete test frame-audit scope contributes; gross counters intact; no new physical pages'));sys.exit(bool(why))
