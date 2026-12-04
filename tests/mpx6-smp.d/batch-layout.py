#!/usr/bin/env python3
"""BATCH-LAYOUT: bound the processor-local delayed-free list and its reservation."""
import contextlib,io,pathlib,re,sys,tempfile

def check(root):
    root=pathlib.Path(root)
    tlb=(root/'kernel/tlb/tlb.lu').read_text()
    asm=(root/'boot/sched.S').read_text()
    smp=(root/'kernel/smp/smp.lu').read_text()
    def number(text,name):
        m=re.search(r'^(?:pub )?const '+name+r': u64 = (\d+)',text,re.M)
        return int(m[1]) if m else None
    cpus=number(smp,'MAX')
    values={k:number(tlb,k) for k in ('BATCH_CPUS','BATCH_BYTES','BATCH_CHUNK','BATCH_FREE')}
    bad=[]
    if values!={'BATCH_CPUS':cpus,'BATCH_BYTES':4096,'BATCH_CHUNK':256,'BATCH_FREE':8} or cpus is None:
        bad.append('missing or changed bounded batch layout: '+str(values))
    reservations=re.findall(r'^pax_tlb_batches:\s*\n\s*\.zero\s+(\d+)\s*\*\s*(\d+)',asm,re.M)
    if reservations!=[('4096',str(cpus))]:bad.append('reservation is not one page per supported processor')
    body=re.search(r'^fn batch_base\(\) -> u64 \{(.*?)^\}',tlb,re.M|re.S)
    if not body or not all(x in body[1] for x in ('pax_tlb_batches','percpu.index()','BATCH_BYTES')):
        bad.append('batch_base is not processor indexed')
    if bad:
        print('FAIL BATCH-LAYOUT: '+'; '.join(bad));return 1
    print(f'PASS BATCH-LAYOUT: {cpus} processor contexts, 4096 bytes each, 256 frame entries at word 8; 262144 bytes')
    return 0

def selftest():
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d)
        for p in ('kernel/tlb','kernel/smp','boot'):(root/p).mkdir(parents=True,exist_ok=True)
        good='const BATCH_CPUS: u64 = 64\nconst BATCH_BYTES: u64 = 4096\nconst BATCH_CHUNK: u64 = 256\nconst BATCH_FREE: u64 = 8\nfn batch_base() -> u64 {\n    unsafe { pax_tlb_batches as u64 } + percpu.index() * BATCH_BYTES\n}\n'
        asm='pax_tlb_batches:\n    .zero 4096 * 64\n'
        (root/'kernel/smp/smp.lu').write_text('pub const MAX: u64 = 64\n')
        for n,t,a,want in (
            ('good',good,asm,0),('missing', '', '',1),
            ('too many entries',good.replace('= 256','= 512'),asm,1),
            ('wrong offset',good.replace('= 8','= 500'),asm,1),
            ('short reservation',good,asm.replace('* 64','* 32'),1),
            ('wrong CPU count',good.replace('= 64','= 32'),asm,1),
            ('shared context',good.replace(' + percpu.index() * BATCH_BYTES',''),asm,1)):
            (root/'kernel/tlb/tlb.lu').write_text(t);(root/'boot/sched.S').write_text(a)
            with contextlib.redirect_stdout(io.StringIO()):got=check(root)
            assert got==want,n
            print('PASS BATCH-LAYOUT-SELFTEST '+n)
    return 0

if __name__=='__main__':
    sys.exit(selftest() if sys.argv[1:]==['--selftest'] else check(sys.argv[1]))
