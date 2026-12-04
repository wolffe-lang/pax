#!/usr/bin/env python3
"""Closed classification of checked-access and mm acquisition contexts."""
import hashlib,json,pathlib,re,runpy,sys

ACQUIRE=re.compile(r'(?<![\w.])(?:(?:sched\.)?mm_(?:take(?:_end|_live|_last|_entry|_restart)?|try(?:_at)?)\()')
ACCESS=re.compile(r'(?<![\w.])(?:uaccess\.\w+|tree\.(?:from_user|to_user))\(')

def collect(fns):
    result={}
    for (mod,name),(rel,line,body) in sorted(fns.items()):
        if not re.match(r'^kernel/[^/]+/[^/]+\.lu$',rel):continue
        lines=[code for _,code in body[1:]]
        calls=[c for c in lines if ACQUIRE.search(c) or ACCESS.search(c)]
        if calls:
            result[mod+'.'+name]=dict(path=rel,sha256=hashlib.sha256('\n'.join(lines).encode()).hexdigest())
    return result

def judge(fns,decl):
    found=collect(fns);why=[]
    for key in sorted(set(found)-set(decl)):why.append('unclassified '+key)
    for key in sorted(set(decl)-set(found)):why.append('stale declaration '+key)
    for key in sorted(set(found)&set(decl)):
        d=decl[key]
        if d.get('class') not in ('a','b') or not d.get('boundary'):
            why.append('invalid classification '+key)
        if any(d.get(k)!=v for k,v in found[key].items()):why.append('changed effect boundary '+key)
        if d.get('class')=='a':
            mod,name=key.split('.')
            code='\n'.join(c for _,c in fns[(mod,name)][2][1:])
            # The only implemented class is the selected stat/directory wrapper.
            # New classes require a separately reviewed proof, not an exemption.
            if key!='user.stat_call' or not re.search(r'mm_take_restart\(nr\)',code):
                why.append('restartable class still has no pre-effect retry '+key)
            elif re.search(r'sched\.mm_take\(',code):
                why.append('restartable class waits under the kernel lock '+key)
            elif not (code.index('mm_take_restart(nr)') < code.index('let a = area()') < code.index('files.') < code.index('sched.mm_give(')):
                why.append('changed restart/effect order '+key)
    return found,why

def selftest():
    fns={('x','copy'):('kernel/x/x.lu',1,[(1,'fn copy() {'),(2,'    uaccess.put(p, a, 1, 4)'),(3,'}')])}
    found=collect(fns);assert set(found)=={'x.copy'}
    d={k:{**v,'class':'b','boundary':'copy may follow effects; no local retry'} for k,v in found.items()}
    assert not judge(fns,d)[1]
    assert judge(fns,{})[1]==['unclassified x.copy']
    assert judge({},d)[1]==['stale declaration x.copy']
    bad={k:{**v,'class':'a'} for k,v in d.items()};assert any('pre-effect retry' in w for w in judge(fns,bad)[1])
    changed={('x','copy'):('kernel/x/x.lu',1,[(1,'fn copy() {'),(2,'    effect()'),(3,'    uaccess.put(p,a,1,4)'),(4,'}')])}
    assert any('changed effect boundary' in w for w in judge(changed,d)[1])
    print('PASS MM-CONTEXT-SELFTEST: closed keys, stale/new contexts, changed effects, locked restartable class')

if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
    root=pathlib.Path(sys.argv[1]);lib=runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    path=root/'notes/mm-contexts.json'
    decl=json.loads(path.read_text()) if path.exists() else {}
    found,why=judge(lib['functions'](root),decl)
    if why:
        print('FAIL MM-CENSUS-(f): '+ '; '.join(why));sys.exit(1)
    b=[k for k,v in decl.items() if v['class']=='b']
    print(f'PASS MM-CENSUS-(f): {len(found)} closed acquisition/access contexts; {len(b)} nested-or-locked residual contexts')
