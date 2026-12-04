#!/usr/bin/env python3
"""Bounded processor-owned exec contexts and private argument vectors."""
import pathlib,re,sys
EXPECTED={'CPUS':64,'BYTES':4096,'ARG_FRAMES':17,'ARG_FIRST':8,'ARG_BYTES':65536,'PATH_AT':65536,'PH_AT':512,'PH_COUNT':64,'PH_BYTES':56}

def judge(module,assembly):
    why=[]
    for key,want in EXPECTED.items():
        m=re.search(r'^(?:pub )?const '+key+r': u64 = (\d+)',module,re.M)
        if not m or int(m[1])!=want:why.append('wrong '+key)
    if 'pax_exec_builds as u64 + c * BYTES' not in module:why.append('context not processor indexed')
    if not re.search(r'\.p2align 12\s+\.globl pax_exec_builds\s+pax_exec_builds:\s+\.zero 4096 \* 64',assembly):why.append('wrong static reservation')
    if 512+64*56!=4096 or 8+17>25:why.append('overlapping layout')
    return why

def selftest():
    module='\n'.join(f'pub const {k}: u64 = {v}' for k,v in EXPECTED.items())+'\npax_exec_builds as u64 + c * BYTES'
    asm='.p2align 12\n.globl pax_exec_builds\npax_exec_builds:\n.zero 4096 * 64\n'
    assert not judge(module,asm);assert judge('',asm)
    for key,value in EXPECTED.items():assert judge(module.replace(f'{key}: u64 = {value}',f'{key}: u64 = {value+1}'),asm),key
    assert judge(module,asm.replace('4096 * 64','4096 * 63'))
    assert judge(module.replace('c * BYTES','0'),asm)
    print('PASS EXEC-BUILD-LAYOUT-SELFTEST: exact layout and twelve negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);p=root/'kernel/execctx/execctx.lu'
    why=judge(p.read_text() if p.exists() else '',(root/'boot/sched.S').read_text())
    print(('FAIL' if why else 'PASS')+' EXEC-BUILD-LAYOUT: '+('; '.join(why) if why else '64 private 4096-byte contexts, seventeen argument frames, 64 cached 56-byte headers'))
    sys.exit(1 if why else 0)
