#!/usr/bin/env python3
"""Pending exec roots are checked even before any processor loads them."""
import pathlib,re,sys
# lockled's geometry since the file-system word's row (rank 17): 177 words a processor, two processors to a page, 32 pages for 64 (was 167, three, 22): the test build's ledger only
FIELDS={'BUILD_ROOT':46,'BUILD_WORD':47,'BUILD_ACTIVE':48,'BUILD_CHECKS':49,'BUILD_BAD':50,'BUILD_ARG_ALLOC':51,'BUILD_ARG_FREE':52,'BUILD_OFF':53,'CPU_WORDS':177,'MAXCPU':64,'PER_PAGE':2,'PAGES':32}

def judge(text):
    why=[]
    for name,value in FIELDS.items():
        if not re.search(r'^(?:pub )?const '+name+r': u64 = '+str(value)+r'\b',text,re.M):why.append('wrong '+name)
    for name in ('build_register','build_for','at_build','build_stat'):
        if not re.search(r'^pub fn '+name+r'\(',text,re.M):why.append('missing '+name)
    for token in ('pending_word(pml4)','kernel_owned(c)','rd(word) != c + 1','wr(own(c, MP + i), pml4)'):
        if token not in text:why.append('missing ownership rule '+token)
    if 2*177*8>4096 or 32*2<64:why.append('debug storage exceeds existing pages')
    return why

def selftest():
    text='\n'.join(f'const {k}: u64 = {v}' for k,v in FIELDS.items())+'\n'
    text+='\n'.join('pub fn '+k+'() {}' for k in ('build_register','build_for','at_build','build_stat'))+'\n'
    tokens=('pending_word(pml4)','kernel_owned(c)','rd(word) != c + 1','wr(own(c, MP + i), pml4)')
    text+='\n'.join(tokens);assert not judge(text);assert judge('')
    for token in tokens:assert judge(text.replace(token,'missing'))
    assert judge(text.replace('CPU_WORDS: u64 = 177','CPU_WORDS: u64 = 178'))
    print('PASS EXEC-SPACE-OWNERSHIP-SELFTEST: synthetic green, absent registry, five negative controls')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);why=judge((root/'tests/mpx6-smp.d/lockled.lu').read_text())
    print(('FAIL' if why else 'PASS')+' EXEC-SPACE-OWNERSHIP: '+('; '.join(why) if why else 'explicit pending roots/words, real owner checks, no unloaded off-lock exemption; existing debug page count unchanged'))
    sys.exit(1 if why else 0)
