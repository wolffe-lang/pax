"""The amended old-pin envelope: exact observations, never arbitrary extra reds."""
from pathlib import Path
import collections,copy,hashlib,json,re,runpy,struct
M=runpy.run_path(str(Path(__file__).with_name('contract.py')))
PASS={'live-hook','date-display','submodule','submodule-policy'}
FAIL={'sample','zone','symlink-pull','missing-upload','missing-ssh','merge185'}

def seeded(s):
    assert M['data'](s,'file.txt')==b'sample\n' and s['file.txt']['mode']==0o644
    assert '.git/refs/heads/main' not in s
    idx=M['data'](s,'.git/index');assert idx[:12]==b'DIRC\0\0\0\2\0\0\0\1' and hashlib.sha1(idx[:-20]).digest()==idx[-20:]
    blob=hashlib.sha1(b'blob 7\0sample\n').hexdigest()
    assert idx[52:72].hex()==blob and struct.unpack_from('>I',idx,36)[0]==0o100644
    assert idx[72:74]==b'\0\x08' and idx[74:83]==b'file.txt\0'
    assert M['object_body'](s,blob,'blob')==b'sample\n'

def envelope(row,spec):
    name=row['name'];before,after=row['before'],row['after']
    if name in ('sample','zone','live-hook'):
        seeded(before);assert before==after and row['status']==2 and row['out']==''
        diagnostic='commit implicit local timezone NPT-5:45' if name=='zone' else 'commit nonempty hooks directory'
        assert row['err']=='den: not yet implemented: '+diagnostic+'\n'
        if name!='zone':
            hook='.git/hooks/pre-commit'+('.sample' if name=='sample' else '')
            assert before[hook]['mode']==0o755 and M['data'](before,hook)==b'#!/bin/sh\nprintf executed >hook-ran\n'
    elif name in spec['helpers']:
        want=spec['helpers'][name]
        assert all(row[k]==want[k] for k in ('status','out','err')) and before==after
    elif name=='symlink-pull':
        assert row['status']==2 and row['out']=='' and row['err'].endswith('den: not yet implemented: merge nonregular tree entry\n')
        old=M['head'](before);new=M['data'](after,'.git/refs/remotes/origin/main').decode().strip()
        assert old=='d89b33a05679fe4fdf0619fb047e440227cc0239' and new=='bd907a2cff4bee83ef8bbcbdcb8706bafa7adf60'
        report=row['err'][:-len('den: not yet implemented: merge nonregular tree entry\n')]
        assert report and M['pull_reporting'](before,old,new,report)
        work=lambda s:{k:v for k,v in s.items() if k!='.git' and not k.startswith('.git/')}
        assert work(before)==work(after) and M['head'](after)==old and M['data'](before,'.git/index')==M['data'](after,'.git/index') and 'link' not in after
        commit=M['object_body'](after,new,'commit');tree=re.match(rb'tree ([0-9a-f]{40})\n',commit)[1].decode()
        blob=hashlib.sha1(b'blob 7\0sample\n').hexdigest();link=hashlib.sha1(b'blob 8\0file.txt').hexdigest()
        assert M['object_body'](after,tree,'tree')==b'100644 file.txt\0'+bytes.fromhex(blob)+b'120000 link\0'+bytes.fromhex(link)
        assert M['object_body'](after,link,'blob')==b'file.txt'
        allowed={'.git/FETCH_HEAD','.git/refs/remotes/origin/main','.git/logs/refs/remotes','.git/logs/refs/remotes/origin','.git/logs/refs/remotes/origin/main'}
        for oid in [new,tree,link]:allowed|={'.git/objects/'+oid[:2],'.git/objects/'+oid[:2]+'/'+oid[2:]}
        assert {k for k in set(before)|set(after) if before.get(k)!=after.get(k)}<=allowed
        url=report.splitlines()[0][5:]
        assert M['data'](after,'.git/FETCH_HEAD')==(new+"\t\tbranch 'main' of "+url+'\n').encode()
    elif name=='merge185':
        old=M['head'](before);new=M['data'](before,'.git/refs/heads/target').decode().strip()
        files={'d0/s0/f0.txt':b'f 0\n','d1/s0/f0.txt':b'f 1\n'}
        assert M['commit_files'](before,old)==M['index_files'](before)==files
        assert M['commit_files'](before,new)==dict(files,**{'d0/s0/f0.txt':b'changed by target\n','zz/new.txt':b'new\n'})
        assert all(M['data'](before,k)==v for k,v in files.items()) and M['data'](before,'zz')==b'untracked\n' and 'zz/new.txt' not in before
        assert not any(k.endswith('.lock') for k in before)
        assert {k for k,v in before.items() if v['kind']!='D' and not k.startswith('.git/')}==set(files)|{'zz'}
        expected=dict(before);expected['d0/s0/f0.txt']=dict(kind='F',mode=0o644,data=b'changed by target\n'.hex())
        hit=re.fullmatch(r'Updating ([0-9a-f]{7,40})\.\.([0-9a-f]{7,40})\n',row['out'])
        assert row['status']==128 and row['err']=='fatal: not_found\n' and hit and old.startswith(hit[1]) and new.startswith(hit[2]) and after==expected

def verify(rows,results,source,freeze):
    spec=freeze['baseline'];assert source==freeze['previous']
    assert set(spec['pass'])==PASS and set(spec['fail'])==FAIL and spec['rows']=={'PASS':32,'FAIL':48} and spec['pin_reds']==4
    keys={(fs,n) for fs in ('ram','home') for n in PASS|FAIL}
    assert len(rows)==len(results)==20 and {(r['filesystem'],r['name']) for r in rows}==keys
    saved={(r['filesystem'],r['row']):r for r in results};assert len(saved)==20 and set(saved)==keys
    counts=collections.Counter()
    for row in rows:
        r=dict(row,source=source,merge_policy=freeze['merge185']);actual=M['judge'](r);kind='PASS' if row['name'] in PASS else 'FAIL'
        assert (actual['kind'],actual['raw_exit'],actual['suite_exit'])==(kind,int(kind=='FAIL'),int(kind=='FAIL'))
        assert all(saved[(row['filesystem'],row['name'])][k]==v for k,v in actual.items())
        envelope(row,spec);counts[kind]+=1
    assert counts=={'PASS':8,'FAIL':12}
    return counts

def metadata(raw,source,binary,uid,profile,freeze):
    assert source in freeze['version_lines'] and re.fullmatch('[0-9a-f]{64}',binary)
    assert re.findall(rb'(?m)^DENC_VERSION ([^\r\n]+)\r?$',raw)==[freeze['version_lines'][source].encode()]
    assert re.findall(rb'(?m)^DENC_ALIAS ([^\r\n]+)\r?$',raw)==[b'den']
    meta=re.findall(rb'DENC_META ([0-9]+) (standard|minimal) ([0-9a-f]{64}) localtime=([01]) zoneinfo=([01])\r?\n',raw)
    zone=b'0' if profile=='minimal' else b'1'
    assert meta==[(str(uid).encode(),profile.encode(),binary.encode(),zone,zone)]
    assert raw.count(('DENC_DONE '+str(uid)+' '+profile).encode())==1 and b'DENC_SETUP_FAIL' not in raw
    rows=M['parse'](raw);assert len(rows)==20 and all(r['uid']==uid and r['profile']==profile for r in rows)
    return rows

def frame(rows,source,binary,freeze,uid,profile):
    def snap(s):return ''.join(e['kind']+' '+format(e['mode'],'o')+' '+k.encode().hex()+' '+(e['data'] or '-')+'\n' for k,e in sorted(s.items()))
    zone='0' if profile=='minimal' else '1'
    text='DENC_SESSION_BEGIN '+str(uid)+' '+profile+'\nDENC_VERSION '+freeze['version_lines'][source]+'\nDENC_ALIAS den\nDENC_META '+str(uid)+' '+profile+' '+binary+' localtime='+zone+' zoneinfo='+zone+'\n'
    for r in rows:text+='DENC_BEGIN '+r['name']+' '+r['filesystem']+' '+str(uid)+' '+profile+'\nDENC_STATUS\n'+str(r['status'])+'\nDENC_OUT\n'+r['out'].encode().hex()+'\nDENC_ERR\n'+r['err'].encode().hex()+'\nDENC_BEFORE\n'+snap(r['before'])+'DENC_AFTER\n'+snap(r['after'])+'DENC_END\n'
    return (text+'DENC_DONE '+str(uid)+' '+profile+'\n').encode()
