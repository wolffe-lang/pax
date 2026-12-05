#!/usr/bin/env python3
"""Bounded processor-owned exec contexts and private argument vectors."""
import pathlib,re,sys
EXPECTED={'CPUS': 64, 'BYTES': 4096, 'ARG_FRAMES': 17, 'ARG_FIRST': 8, 'ARG_BYTES': 65536, 'PATH_AT': 65536, 'PH_AT': 512, 'PH_COUNT': 64, 'PH_BYTES': 56, 'ROOT': 1, 'CALLER': 2, 'TID': 3, 'EPOCH': 4, 'ACTIVE': 5, 'ARG_COUNT': 6, 'ARG_USED': 7, 'ARGC': 25, 'ENVC': 26, 'AE': 27, 'EE': 28, 'PL': 29, 'FILE': 30, 'ENTRY': 31, 'LEADER': 32, 'OWNER': 33, 'OWNER_TID': 34, 'OLD_CR3': 35, 'INODE': 36, 'SIZE': 37, 'STACK_PAGES': 38, 'SP': 39, 'TOP': 40, 'PHDR': 41, 'PHENT': 42, 'PHNUM': 43, 'RUID': 44, 'RGID': 45, 'EUID': 46, 'EGID': 47, 'SECURE': 48, 'RANDOM0': 49, 'RANDOM1': 50, 'COMM0': 51, 'COMM1': 52, 'COMM_LEN': 53, 'KERNEL_ROOT': 54}

def judge(module,assembly,elf):
    why=[]
    for key,want in EXPECTED.items():
        m=re.search(r'^(?:pub )?const '+key+r': u64 = (\d+)',module,re.M)
        if not m or int(m[1])!=want:why.append('wrong '+key)
    if 'pax_exec_builds as u64 + c * BYTES' not in module:why.append('context not processor indexed')
    if not re.search(r'\.p2align 12\s+\.globl pax_exec_builds\s+pax_exec_builds:\s+\.zero 4096 \* 64',assembly):why.append('wrong static reservation')
    if 512+64*56!=4096 or 8+17>25:why.append('overlapping layout')
    if not re.search(r'^const MAX_PHNUM: u64 = 64\b',elf,re.M):why.append('ELF header count differs from cache')
    return why

def selftest():
    module='\n'.join(f'pub const {k}: u64 = {v}' for k,v in EXPECTED.items())+'\npax_exec_builds as u64 + c * BYTES'
    asm='.p2align 12\n.globl pax_exec_builds\npax_exec_builds:\n.zero 4096 * 64\n'
    elf='const MAX_PHNUM: u64 = 64'
    assert not judge(module,asm,elf);assert judge('',asm,elf)
    for key,value in EXPECTED.items():assert judge(module.replace(f'{key}: u64 = {value}',f'{key}: u64 = {value+1}'),asm,elf),key
    assert judge(module,asm.replace('4096 * 64','4096 * 63'),elf)
    assert judge(module.replace('c * BYTES','0'),asm,elf)
    assert judge(module,asm,elf.replace('64','65'))
    print(f'PASS EXEC-BUILD-LAYOUT-SELFTEST: exact layout and {len(EXPECTED)+4} negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);p=root/'kernel/execctx/execctx.lu'
    why=judge(p.read_text() if p.exists() else '',(root/'boot/sched.S').read_text(),(root/'kernel/elf/elf.lu').read_text())
    print(('FAIL' if why else 'PASS')+' EXEC-BUILD-LAYOUT: '+('; '.join(why) if why else '64 private 4096-byte contexts, seventeen argument frames, 64 cached 56-byte headers'))
    sys.exit(1 if why else 0)
