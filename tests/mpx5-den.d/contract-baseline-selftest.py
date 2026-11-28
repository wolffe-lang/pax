#!/usr/bin/env python3
"""The old-pin amendment accepts exactly its measured set and safety envelopes."""
from pathlib import Path
import copy,json,runpy
HERE=Path(__file__).resolve().parent
B=runpy.run_path(str(HERE/'baseline.py'));freeze=json.loads((HERE/'contract-pin.json').read_text());fixture=json.loads((HERE/'baseline-captured.json').read_text())
rows=[dict(copy.deepcopy(r),filesystem=fs) for fs in ('ram','home') for r in fixture]
def results(rows):return [dict(row=r['name'],filesystem=r['filesystem'],**B['M']['judge'](dict(r,source=freeze['previous'],merge_policy=freeze['merge185']))) for r in rows]
def verify(rows,verdicts=None):return B['verify'](rows,results(rows) if verdicts is None else verdicts,freeze['previous'],freeze)
def reject(name,fn):
    try:fn()
    except (AssertionError,KeyError,ValueError,IndexError):print('PASS baseline-reject-'+name,flush=True)
    else:raise AssertionError('accepted '+name)
assert verify(rows)=={'PASS':8,'FAIL':12};print('PASS exact-amended-baseline-eight-PASS-twelve-FAIL-per-session',flush=True)
for name,change in [
 ('helper-status',lambda r:r.update(status=128)),('helper-diagnostic',lambda r:r.update(err='den: not yet implemented: clone\n')),('helper-stdout',lambda r:r.update(out='unexpected\n')),('helper-write',lambda r:r['after'].update({'unexpected':dict(kind='F',mode=0o644,data='78')}))]:
    x=copy.deepcopy(rows);r=next(r for r in x if r['name']=='missing-upload');change(r);reject(name,lambda:verify(x))
x=copy.deepcopy(rows);r=next(r for r in x if r['name']=='merge185');r['after']['unexpected']=dict(kind='F',mode=0o644,data='78');reject('merge-extra-write',lambda:verify(x))
x=copy.deepcopy(rows);next(r for r in x if r['name']=='date-display')['status']=2;reject('additional-FAIL',lambda:verify(x))
x=results(rows);next(r for r in x if r['row']=='sample')['kind']='PASS';reject('missing-required-FAIL',lambda:verify(rows,x))
reject('missing-case',lambda:verify(rows[:-1]));reject('duplicate-case',lambda:verify(rows[:-1]+[rows[0]]))
x=copy.deepcopy(rows);r=next(r for r in x if r['name']=='sample');r['before']['file.txt']['data']=r['after']['file.txt']['data']='77726f6e670a';reject('invalid-seeded-state',lambda:verify(x))
raw=B['frame'](rows,freeze['previous'],'a'*64,freeze,0,'minimal');B['metadata'](raw,freeze['previous'],'a'*64,0,'minimal',freeze)
for name,change in [('alias',lambda b:b.replace(b'DENC_ALIAS den',b'DENC_ALIAS wrong')),('version',lambda b:b.replace(b'den 0.0.0 (built with wolf 0.2.36)',b'wrong version')),('binary',lambda b:b.replace(b'a'*64,b'b'*64)),('completion',lambda b:b.replace(b'DENC_DONE',b'BROKEN_DONE'))]:
    reject(name,lambda:B['metadata'](change(raw),freeze['previous'],'a'*64,0,'minimal',freeze))
print('PASS baseline source/version/alias remain independently checked despite target-pin red',flush=True)
