#!/usr/bin/env python3
"""Normal fetch stderr is bound protocol data, not an arbitrary-error allowlist."""
from pathlib import Path
import copy,json,runpy,tempfile
M=runpy.run_path(str(Path(__file__).with_name('contract.py')))
def file(b):return dict(kind='F',mode=0o644,data=b.hex())
with tempfile.TemporaryDirectory() as td:
    seed=Path(td)/'seed';runpy.run_path(str(Path(__file__).with_name('contract-seed.py')))['prepare'](seed)
    ids=json.loads((seed/'ids.json').read_text())
    before={'.git/'+str(p.relative_to(seed/'symlink-src')):file(p.read_bytes()) for p in (seed/'symlink-src').rglob('*') if p.is_file()}
    url='file:///fixture/symlink-src';before['.git/config']=file(b'[core]\n\tbare = false\n[remote "origin"]\n\turl = '+url.encode()+b'\n')
    after=copy.deepcopy(before);after['.git/refs/heads/main']=file((ids['target']+'\n').encode());after['file.txt']=file(b'sample\n');after['link']=dict(kind='L',mode=0o777,data=b'file.txt'.hex())
    report='From '+url+'\n   '+ids['initial'][:7]+'..'+ids['target'][:7]+'  main       -> origin/main\n'
    row=dict(name='symlink-pull',status=0,out='',err=report,before=before,after=after)
    def check(label,r,want):
        got=M['judge'](r);assert got['kind']==want,(label,got);print('PASS '+label,flush=True)
    check('pull-native-Git-shaped-bound-fetch-report',row,'PASS')
    for width in (8,12,40):
        x=copy.deepcopy(row);old=ids['initial'][:width];new=ids['target'][:width]
        x['err']='From '+url+'\n   '+old+'..'+new+'  main       -> origin/main\n'
        check('pull-report-bound-width'+str(width),x,'PASS')
        y=copy.deepcopy(x);wrong=old[:-1]+('0' if old[-1]!='0' else '1');y['err']=y['err'].replace(old,wrong,1)
        check('pull-report-reject-wrong-beyond-seven-width'+str(width),y,'FAIL')
    for label,stderr in [('quiet',''),('wrong-url',report.replace('/fixture/','/other/')),('wrong-old',report.replace(ids['initial'][:7],'0'*7)),('wrong-new',report.replace(ids['target'][:7],'0'*7)),('warning',report+'warning: unexpected\n'),('fatal',report+'fatal: broken\n'),('wrong-ref',report.replace('origin/main','origin/other')),('extra-line','unbound\n'+report)]:
        x=copy.deepcopy(row);x['err']=stderr;check('pull-report-'+label,x,'PASS' if label=='quiet' else 'FAIL')
    x=copy.deepcopy(row);x['status']=2;check('pull-report-does-not-mask-nonzero',x,'FAIL')
