#!/usr/bin/env python3
"""Bounded processor-owned exec contexts and private argument vectors.

pax#718: the argument frames are no longer a fixed seventeen in the context page's header; each processor has a
vector page of its own (`pax_exec_args`, ARG_SLOTS frame addresses), and an exec takes only the frames its bytes need:
the filename's at PATH_AT, the strings' from STR_AT, and between them the room a `#!` chain's interpreters, arguments
and script path take in front of the strings. The capacity is derived here from the sources: the most a vector may
charge at PAX's stack (a quarter of procfs's USER_STACK_PAGES, as execve(2)'s limit) fits the slots, and the most a
chain of SCRIPTS `#!` lines (each at most HEAD - 1 bytes, its interpreter and argument with their NULs) and the
script's path (PATH_MAX and a NUL) put in front of the strings fits between the filename's frame and STR_AT."""
import pathlib,re,sys
EXPECTED={'CPUS': 64, 'BYTES': 4096, 'ARG_SLOTS': 512, 'PATH_AT': 0, 'STR_AT': 12288, 'PH_AT': 512, 'PH_COUNT': 64, 'PH_BYTES': 56, 'ROOT': 1, 'CALLER': 2, 'TID': 3, 'EPOCH': 4, 'ACTIVE': 5, 'ARG_COUNT': 6, 'ARG_TOP': 7, 'ARGC': 25, 'ENVC': 26, 'AE': 27, 'EE': 28, 'PL': 29, 'FILE': 30, 'ENTRY': 31, 'LEADER': 32, 'OWNER': 33, 'OWNER_TID': 34, 'OLD_CR3': 35, 'INODE': 36, 'SIZE': 37, 'STACK_PAGES': 38, 'SP': 39, 'TOP': 40, 'PHDR': 41, 'PHENT': 42, 'PHNUM': 43, 'RUID': 44, 'RGID': 45, 'EUID': 46, 'EGID': 47, 'SECURE': 48, 'RANDOM0': 49, 'RANDOM1': 50, 'COMM0': 51, 'COMM1': 52, 'COMM_LEN': 53, 'KERNEL_ROOT': 54, 'ARG_START': 55, 'DEMAND': 56}
GONE=('ARG_FRAMES','ARG_FIRST','ARG_BYTES','ARG_USED')  # #650's fixed seventeen frames and its 64 KiB bound
SIZES=('CPUS','BYTES','ARG_SLOTS','PATH_AT','STR_AT','PH_AT','PH_COUNT','PH_BYTES')  # not header words
PATH_MAX=4095

def const(text,name):
    m=re.search(r'^(?:pub )?const '+name+r': u64 = (\d+)\b',text,re.M)
    return int(m[1]) if m else None

def judge(module,assembly,elf,procfs='',process=''):
    why=[]
    for key,want in EXPECTED.items():
        if const(module,key)!=want:why.append('wrong '+key)
    for key in GONE:
        if re.search(r'^(?:pub )?const '+key+r':',module,re.M):why.append('fixed argument staging left: '+key)
    if 'pax_exec_builds as u64 + c * BYTES' not in module:why.append('context not processor indexed')
    if 'pax_exec_args as u64 + c * BYTES' not in module:why.append('argument vector not processor indexed')
    if not re.search(r'\.p2align 12\s+\.globl pax_exec_builds\s+pax_exec_builds:\s+\.zero 4096 \* 64',assembly):why.append('wrong static reservation')
    if not re.search(r'\.p2align 12\s+\.globl pax_exec_args\s+pax_exec_args:\s+\.zero 4096 \* 64',assembly):why.append('wrong argument vector reservation')
    words=[v for k,v in EXPECTED.items() if k not in SIZES]
    if 512+64*56!=4096 or any(not 0<v<64 for v in words) or len(set(words))!=len(words):why.append('overlapping layout')
    if not re.search(r'^const MAX_PHNUM: u64 = 64\b',elf,re.M):why.append('ELF header count differs from cache')
    pages,head,scripts=const(procfs,'USER_STACK_PAGES'),const(process,'HEAD'),const(process,'SCRIPTS')
    if None in (pages,head,scripts):
        why.append('capacity not derivable (USER_STACK_PAGES, HEAD, SCRIPTS)')
    else:
        limit=min(max(pages*4096//4,131072),6291456)
        if (EXPECTED['STR_AT']+limit)//4096+1>EXPECTED['ARG_SLOTS']:why.append('argument vector too small for the stack limit')
        if EXPECTED['PATH_AT']+4096+scripts*(head-1)+PATH_MAX+1>EXPECTED['STR_AT']:why.append('no room before the strings for a #! chain')
    return why

def selftest():
    module='\n'.join(f'pub const {k}: u64 = {v}' for k,v in EXPECTED.items())+'\npax_exec_builds as u64 + c * BYTES\npax_exec_args as u64 + c * BYTES'
    asm='.p2align 12\n.globl pax_exec_builds\npax_exec_builds:\n.zero 4096 * 64\n.p2align 12\n.globl pax_exec_args\npax_exec_args:\n.zero 4096 * 64\n'
    elf='const MAX_PHNUM: u64 = 64'
    procfs='pub const USER_STACK_PAGES: u64 = 256'
    process='const HEAD: u64 = 256\nconst SCRIPTS: u64 = 5'
    assert not judge(module,asm,elf,procfs,process);assert judge('',asm,elf,procfs,process)
    for key,value in EXPECTED.items():assert judge(module.replace(f'{key}: u64 = {value}\n',f'{key}: u64 = {value+1}\n'),asm,elf,procfs,process),key
    for key in GONE:assert judge(module+f'\npub const {key}: u64 = 17',asm,elf,procfs,process),key
    assert judge(module,asm.replace('4096 * 64','4096 * 63',1),elf,procfs,process)
    assert judge(module,asm.replace('pax_exec_args:\n.zero 4096 * 64','pax_exec_args:\n.zero 4096 * 63'),elf,procfs,process)
    assert judge(module.replace('c * BYTES','0',1),asm,elf,procfs,process)
    assert judge(module.replace('pax_exec_args as u64 + c * BYTES','pax_exec_args as u64'),asm,elf,procfs,process)
    assert judge(module,asm,elf.replace('64','65'),procfs,process)
    assert judge(module,asm,elf,'pub const USER_STACK_PAGES: u64 = 2048',process)  # an 8 MiB stack: 2 MiB of strings
    assert judge(module,asm,elf,procfs,'const HEAD: u64 = 256\nconst SCRIPTS: u64 = 40')  # forty scripts' fronts
    assert judge(module,asm,elf,'',process)
    print(f'PASS EXEC-BUILD-LAYOUT-SELFTEST: exact layout and {len(EXPECTED)+len(GONE)+9} negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);p=root/'kernel/execctx/execctx.lu'
    why=judge(p.read_text() if p.exists() else '',(root/'boot/sched.S').read_text(),(root/'kernel/elf/elf.lu').read_text(),
              (root/'kernel/procfs/procfs.lu').read_text(),(root/'kernel/process/process.lu').read_text())
    print(('FAIL' if why else 'PASS')+' EXEC-BUILD-LAYOUT: '+('; '.join(why) if why else '64 private 4096-byte contexts, a 512-frame argument vector a processor (the limit at the stack and a #! chain fit), 64 cached 56-byte headers'))
    sys.exit(1 if why else 0)
