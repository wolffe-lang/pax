#!/usr/bin/env python3
"""Shared mailbox mechanics stay below both tlb and test instrumentation."""
import pathlib,re,runpy,sys

def judge(b,imports):
 required=('tlbmail.pending','tlbmail.complete','tlbmail.stopped','tlbmail.drop_range','tlb.answer','testwords.exec_wait')
 if any(k not in b for k in required):return ['missing shared mailbox layer']
 why=[]
 if set(imports)!={'ipi','panic','percpu'}:why.append('shared layer depends on upper module')
 for name,order in {'tlb.answer':('tlbmail.pending()','testwords.op(r)','tlbmail.complete(r)'),
                    'testwords.exec_wait':('tlbmail.pending()','op(r)','tlbmail.complete(r)'),
                    'tlbmail.pending':('percpu.TLB_ACK','ipi.STOP','stopped(me, g,','return r'),
                    'tlbmail.complete':('INVLPG','RANGE','percpu.TLB,','percpu.TLB_ACK, g'),
                    'tlbmail.stopped':('percpu.CAUSE, cause','percpu.STATE, percpu.STOPPED','percpu.TLB,','percpu.TLB_ACK, g','pax_ap_stop()')}.items():
  at=0
  for marker in order:
   hit=b[name].find(marker,at)
   if hit<0:why.append('changed mailbox ordering '+name);break
   at=hit+len(marker)
 if 'testwords.' in b['tlbmail.pending']+b['tlbmail.complete']:why.append('test dispatch moved into lower layer')
 for marker in ('n > BATCH_CHUNK','0xffffffffffffffff - (n - 1) * PAGE','n > 32 && first < KERNEL_HALF','pax_set_cr3(pax_cr3())','pax_invlpg(first + k * PAGE)'):
  if marker not in b['tlbmail.drop_range']:why.append('changed bounded range rule')
 return why

def selftest():
 b={'tlbmail.pending':'percpu.TLB_ACK ipi.STOP stopped(me, g, return r','tlbmail.complete':'INVLPG RANGE percpu.TLB, percpu.TLB_ACK, g',
 'tlbmail.stopped':'percpu.CAUSE, cause percpu.STATE, percpu.STOPPED percpu.TLB, percpu.TLB_ACK, g pax_ap_stop()',
 'tlbmail.drop_range':'n > BATCH_CHUNK 0xffffffffffffffff - (n - 1) * PAGE n > 32 && first < KERNEL_HALF pax_set_cr3(pax_cr3()) pax_invlpg(first + k * PAGE)',
 'tlb.answer':'tlbmail.pending() testwords.op(r) tlbmail.complete(r)','testwords.exec_wait':'tlbmail.pending() op(r) tlbmail.complete(r)'}
 imports=['ipi','panic','percpu'];assert not judge(b,imports);assert judge({},imports);assert judge(b,imports+['testwords'])
 for name,marker in (('tlb.answer','testwords.op(r)'),('testwords.exec_wait','tlbmail.complete(r)'),('tlbmail.pending','ipi.STOP'),('tlbmail.complete','RANGE'),('tlbmail.stopped','percpu.TLB_ACK, g'),('tlbmail.drop_range','n > BATCH_CHUNK')):
  bad=dict(b);bad[name]=bad[name].replace(marker,'missing');assert judge(bad,imports)
 print('PASS MAILBOX-LAYER-SELFTEST: shared lower layer, dispatch/ACK/STOP order and bounded ranges; eight negative controls')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 root=pathlib.Path(sys.argv[1]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')));fns=lib['functions'](root);b={'.'.join(k):'\n'.join(c for _,c in v[2]) for k,v in fns.items()}
 text=(root/'tests/mpx6-smp.d/testwords.lu').read_text();m=re.search(r'^fn exec_wait\([^\n]*\n(.*?)^}',text,re.M|re.S)
 if m:b['testwords.exec_wait']=m[1]
 p=root/'kernel/tlbmail/tlbmail.lu';imports=re.findall(r'^use (\w+)\s*$',p.read_text(),re.M) if p.exists() else []
 why=judge(b,imports);print(('FAIL' if why else 'PASS')+' MAILBOX-LAYER: '+('; '.join(why) if why else 'shared acyclic request mechanics, test dispatch preserved before ACK, STOP and range rules unchanged'));sys.exit(bool(why))
