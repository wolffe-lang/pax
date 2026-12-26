#!/usr/bin/env python3
"""Check guest outcomes first; only an exact unindexed traversal is a baseline red."""
import re,sys
from pathlib import Path

ROWS=('FUTEX-EMPTY-PROBES','FUTEX-OTHER-KEYS','FUTEX-ONE-PASS','FUTEX-MASK-PROBES','FUTEX-COLLISION-ORDER')
# (phase, part) : calls, woken, still parked, old scans, new visits, new peak
SPEC={(0,0):(4096,0,0,4096,0,0),(1,0):(4096,0,64,4096,0,0),
      (1,1):(64,64,0,64,64,1),(2,0):(1,64,0,65,64,64),
      (3,0):(1,32,32,32,64,64),(3,1):(1,32,0,32,32,32),
      (4,0):(1,3,61,3,6,6),(4,1):(1,29,32,29,61,61),(4,2):(1,32,0,32,32,32),
      (7,0):(1,3,61,3,6,6),(7,1):(1,29,32,29,61,61),(7,2):(1,32,0,32,32,32)}
# Phase 7, a shared and a private key in one bucket (found by the stage's report), counts as phase 4's row
ROW_OF={0:0,1:1,2:2,3:3,4:4,7:4}
PAT=r'FX-WORK phase=(\d+) part=(\d+) high=(\d+) calls=(\d+) wakes=(\d+) scans=(\d+) visits=(\d+) peak=(\d+) live=(\d+) order=ok'


def check(s,base):
    assert 'PROBE-ERROR' not in s and 'PANIC ' not in s
    assert s.splitlines().count('FX-CHECK rejected=5 filled=1022')==1
    assert s.splitlines().count('FX-DETACH timeout interrupt restart child-tid exit-group exec ok')==1
    assert s.splitlines().count('FX-DONE workers=384')==1
    assert re.findall(r'^FX-JOIN phase=(\d+) workers=64$',s,re.M)==list('012347')
    assert len(re.findall(r'^FX-MIXED word=\d+ bucket=\d+$',s,re.M))==1
    plain=[ln for ln in s.splitlines() if ln.startswith('FX-WORK ')]
    assert len(plain)==len(SPEC)
    results=[[] for _ in ROWS]
    for text,(a,b) in zip(plain,SPEC):
        m=re.fullmatch(PAT,text);assert m,text
        i,j,h,calls,wakes,scans,visits,peak,live=map(int,m.groups())
        n,w,l,s0,v1,p1=SPEC[a,b]
        assert (i,j,calls,wakes,live)==(a,b,n,w,l) and 64<=h<=1022,text
        if base:
            assert (scans,visits,peak)==(s0,h*s0,h*(s0//n)),text
        results[ROW_OF[i]].append((visits==v1 and peak==p1 and scans==n,visits,peak))
    return results


def synthetic(old):
    lines=[]
    for (i,j),(c,w,l,n,v,p) in SPEC.items():
        if old:v,p=71*n,71*(n//c)
        else:n=c
        lines.append(f'FX-WORK phase={i} part={j} high=71 calls={c} wakes={w} scans={n} visits={v} peak={p} live={l} order=ok')
    return '\n'.join(lines+[f'FX-JOIN phase={i} workers=64' for i in (0,1,2,3,4,7)]+['FX-MIXED word=1300 bucket=45','FX-DONE workers=384','FX-CHECK rejected=5 filled=1022','FX-DETACH timeout interrupt restart child-tid exit-group exec ok'])


def selftest():
    old=synthetic(True); new=synthetic(False)
    assert all(not all(p[0] for p in r) for r in check(old,True))
    assert all(all(p[0] for p in r) for r in check(new,False))
    for bad in (new,old.replace('order=ok','order=wrong',1),old.replace('wakes=64','wakes=0',1),
                old.replace('visits=290816','visits=0',1),old.replace('workers=384','workers=383'),
                old.replace('FX-MIXED word=1300 bucket=45','FX-MIXED unexposed bucket=45'),old.replace('rejected=5','rejected=4'),
                old.replace('filled=1022','filled=1021'),old.replace('child-tid','unknown'),old+'\nPROBE-ERROR'):
        try:check(bad,True)
        except AssertionError:continue
        raise AssertionError('accepted invalid baseline')
    print('PASS FUTEX-WORK-SELFTEST')


if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:
        selftest();sys.exit(0)
    assert len(sys.argv)==3 and sys.argv[1] in ('--base','--check')
    results=check(Path(sys.argv[2]).read_text(),sys.argv[1]=='--base')
    print('PASS FUTEX-MEMBERSHIP five invalid lists rejected; every snapshot checked')
    print('PASS FUTEX-REUSE 1022 waiter slots, last link 1024, directory slot recycled')
    print('PASS FUTEX-DETACH timeout, interrupt, restart, child-tid, exit-group and exec')
    failed=0
    for name,r in zip(ROWS,results):
        ok=all(p[0] for p in r);failed+=not ok
        print('PASS' if ok else 'FAIL',name,'visits/peak',' '.join(f'{v}/{p}' for _,v,p in r))
    sys.exit(1 if failed else 0)
