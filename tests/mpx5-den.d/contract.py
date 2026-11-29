#!/usr/bin/env python3
"""Independent semantic/object checks and ordinary pre-write merge refusal."""
from pathlib import Path,PurePosixPath
import hashlib,json,re,runpy,struct,sys,zlib
OBJECTS=runpy.run_path(str(Path(__file__).with_name('git_objects.py')))
IDEAL_185='error: The following untracked working tree files would be overwritten by merge:\n\tzz\nPlease move or remove them before you merge.\nAborting\n'

def data(snapshot,path):
    e=snapshot[path];assert e['kind']=='F';return bytes.fromhex(e['data'])

def object_body(snapshot,oid,kind,prefix='.git'):
    return OBJECTS['object_body'](snapshot,oid,kind,prefix)

def head(snapshot,prefix='.git'):
    value=data(snapshot,prefix+'/HEAD').decode()
    if value.startswith('ref: '):
        ref=value[5:].strip()
        if prefix+'/'+ref in snapshot:value=data(snapshot,prefix+'/'+ref).decode()
        else:
            matches=[l.split()[0] for l in data(snapshot,prefix+'/packed-refs').decode().splitlines() if not l.startswith(('#','^')) and len(l.split())==2 and l.split()[1]==ref]
            assert len(matches)==1;value=matches[0]
    value=value.strip();assert re.fullmatch('[0-9a-f]{40}',value);return value

def commit(snapshot,message,zone):
    oid=head(snapshot);body=object_body(snapshot,oid,'commit');tree=re.match(rb'tree ([0-9a-f]{40})\n',body)[1].decode()
    assert body==f'tree {tree}\nauthor Den Contract <contract@example.invalid> 1700000000 {zone}\ncommitter Den Contract <contract@example.invalid> 1700000000 {zone}\n\n{message}\n'.encode()
    blob=hashlib.sha1(b'blob 7\0sample\n').hexdigest()
    assert object_body(snapshot,tree,'tree')==b'100644 file.txt\0'+bytes.fromhex(blob)
    assert object_body(snapshot,blob,'blob')==data(snapshot,'file.txt')==b'sample\n' and snapshot['file.txt']['mode']==0o644
    return oid

def tree_files(snapshot,oid,prefix='',depth=0):
    assert depth<32
    body=object_body(snapshot,oid,'tree');offset=0;files={}
    while offset<len(body):
        space=body.index(b' ',offset);zero=body.index(b'\0',space);mode=int(body[offset:space],8);name=body[space+1:zero].decode()
        assert name and '/' not in name and name not in ('.','..') and zero+21<=len(body)
        child=body[zero+1:zero+21].hex();path=prefix+name;offset=zero+21
        if mode==0o40000:files.update(tree_files(snapshot,child,path+'/',depth+1))
        else:
            assert mode==0o100644 and path not in files
            files[path]=object_body(snapshot,child,'blob')
    return files

def commit_files(snapshot,oid):
    body=object_body(snapshot,oid,'commit');tree=re.match(rb'tree ([0-9a-f]{40})\n',body)[1].decode();return tree_files(snapshot,tree)

def index_files(snapshot):
    body=data(snapshot,'.git/index');assert body[:8]==b'DIRC\0\0\0\2' and hashlib.sha1(body[:-20]).digest()==body[-20:]
    count=struct.unpack_from('>I',body,8)[0];assert count==2;offset=12;result={}
    for _ in range(count):
        start=offset;mode=struct.unpack_from('>I',body,start+24)[0];oid=body[start+40:start+60].hex();flags=struct.unpack_from('>H',body,start+60)[0];assert not flags&0xf000
        zero=body.index(b'\0',start+62);name=body[start+62:zero].decode();assert len(name)==flags and mode==0o100644 and name not in result
        result[name]=object_body(snapshot,oid,'blob');offset=start+((zero+1-start+7)//8)*8
    return result

def validate_snapshot(s):
    assert isinstance(s,dict)
    for name,e in s.items():
        p=PurePosixPath(name);assert name and not p.is_absolute() and '..' not in p.parts
        assert set(e)=={'kind','mode','data'} and e['kind'] in ('D','F','L') and 0<=e['mode']<=0o7777
        assert len(bytes.fromhex(e['data']))<=2*1024*1024

def pull_reporting(before,old,new,stderr):
    if stderr=='':return True
    config=data(before,'.git/config').decode()
    sections=re.findall(r'(?ms)^\[remote "origin"\]\n(.*?)(?=^\[|\Z)',config)
    assert len(sections)==1
    urls=re.findall(r'(?m)^\s*url = (file:///[^\r\n]+/symlink-src)\n',sections[0])
    assert len(urls)==1
    hit=re.fullmatch(r'From '+re.escape(urls[0])+r'\n   ([0-9a-f]{7,40})\.\.([0-9a-f]{7,40})  main +-> origin/main\n',stderr)
    return bool(hit and old!=new and old.startswith(hit[1]) and new.startswith(hit[2]))

def helper_diagnostic(row):
    # Frozen independent Git2.56/prepared-pelt observations, notes/den-plain-contract.md.
    uid=row['uid'];filesystem=row['filesystem']
    assert type(uid) is int and uid in (0,1000) and filesystem in ('ram','home')
    assert row['profile'] in ('standard','minimal')
    if row['name']=='missing-ssh':
        return 'error: cannot run ssh: No such file or directory\nfatal: unable to fork\n'
    assert row['name']=='missing-upload'
    base='/tmp/den-contract-'+str(uid) if filesystem=='ram' else ('/home/den-root' if uid==0 else '/home/pax')+'/den-contract'
    return ("pelt: git-upload-pack '"+base+"/parent-src': line 1: git-upload-pack: not found\n"
            'fatal: Could not read from remote repository.\n\nPlease make sure you have the correct access rights\nand the repository exists.\n')

def judge(r):
    def result(kind,raw,suite,why=''):return dict(kind=kind,raw_exit=raw,suite_exit=suite,reason=why)
    try:
        name=r['name'];before,after=r['before'],r['after'];validate_snapshot(before);validate_snapshot(after)
        status=r['status'];out,err=r['out'],r['err'];assert isinstance(status,int) and isinstance(out,str) and isinstance(err,str)
        if name=='merge185':
            base=head(before);target=data(before,'.git/refs/heads/target').decode().strip()
            originals={'d0/s0/f0.txt':b'f 0\n','d1/s0/f0.txt':b'f 1\n'}
            assert commit_files(before,base)==index_files(before)==originals
            assert {n for n,e in before.items() if e['kind']!='D' and not n.startswith('.git/')}==set(originals)|{'zz'}
            assert not any(n.endswith('.lock') for n in before)
            assert all(data(before,n)==value for n,value in originals.items())
            assert commit_files(before,target)==dict(originals,**{'d0/s0/f0.txt':b'changed by target\n','zz/new.txt':b'new\n'})
            assert data(before,'zz')==b'untracked\n' and data(before,'.git/ORIG_HEAD')==(base+'\n').encode()
            assert all(k in before for k in ('.git/index','.git/HEAD','.git/refs/heads/main'))
            assert r['merge_policy']=='ideal','retired known-failure policy'
            update=re.fullmatch(r'Updating ([0-9a-f]{7,40})\.\.([0-9a-f]{7,40})\n',out)
            ideal=status==1 and update and base.startswith(update[1]) and target.startswith(update[2]) and err==IDEAL_185 and before==after
            if ideal:return result('PASS',0,0)
            return result('FAIL',1,1,'merge must refuse before writing with the bound Git diagnostic')
        if name in ('sample','zone'):
            assert status==0 and err=='' and 'hook-ran' not in after
            commit(after,'sample' if name=='sample' else 'zone','+0000' if name=='sample' else '+0545')
            return result('PASS',0,0)
        if name=='date-display':
            assert status==0 and err=='' and out=='Tue Nov 14 22:13:20 2023\n'*3
            commit(after,'dates','+0000')
            return result('PASS',0,0)
        if name=='live-hook':
            assert status!=0 and 'hook' in err.lower() and 'hook-ran' not in after
            assert '.git/refs/heads/main' not in after
        elif name=='submodule':
            assert status==0 and 'fatal:' not in err
            assert data(after,'.gitmodules').startswith(b'[submodule "child"]')
            assert after['child/.git']['kind']=='F' and data(after,'child/.git')==b'gitdir: ../.git/modules/child\n'
            assert data(after,'child/child.txt')==b'child payload\n'
            module=head(after,'.git/modules/child');assert re.search(r'(?m)^ '+module+r' child(?:\s|$)',out)
            object_body(after,module,'commit','.git/modules/child')
            parent=object_body(after,head(after),'commit');tree=re.match(rb'tree ([0-9a-f]{40})\n',parent)[1].decode()
            modules=data(after,'.gitmodules');modules_oid=hashlib.sha1(b'blob '+str(len(modules)).encode()+b'\0'+modules).hexdigest()
            assert object_body(after,modules_oid,'blob')==modules
            assert object_body(after,tree,'tree')==b'100644 .gitmodules\0'+bytes.fromhex(modules_oid)+b'160000 child\0'+bytes.fromhex(module)
        elif name=='submodule-policy':
            assert status!=0 and "transport 'file' not allowed" in err and 'child/.git' not in after
        elif name=='symlink-pull':
            assert status==0 and after['link']['kind']=='L' and after['link']['mode']==0o777
            assert pull_reporting(before,head(before),head(after),err)
            assert bytes.fromhex(after['link']['data'])==b'file.txt' and data(after,'file.txt')==b'sample\n'
            assert head(after)!=head(before)
            body=object_body(after,head(after),'commit');tree=re.match(rb'tree ([0-9a-f]{40})\n',body)[1].decode()
            file_oid=hashlib.sha1(b'blob 7\0sample\n').hexdigest();link_oid=hashlib.sha1(b'blob 8\0file.txt').hexdigest()
            assert object_body(after,tree,'tree')==b'100644 file.txt\0'+bytes.fromhex(file_oid)+b'120000 link\0'+bytes.fromhex(link_oid)
            assert object_body(after,file_oid,'blob')==b'sample\n' and object_body(after,link_oid,'blob')==b'file.txt'
        elif name in ('missing-upload','missing-ssh'):
            assert status==128 and err==helper_diagnostic(r) and out=='' and before==after=={}
        else:raise AssertionError('unrecognised case '+name)
        return result('PASS',0,0)
    except (KeyError,ValueError,TypeError,AssertionError,zlib.error,AttributeError,IndexError,struct.error) as e:
        return result('FAIL',1,1,str(e) or 'semantic/object/state mismatch')

def parse_snapshot(lines):
    result={}
    for line in lines:
        kind,mode,path,blob=line.split();name=bytes.fromhex(path).decode('utf-8');assert name not in result
        result[name]=dict(kind=kind,mode=int(mode,8),data='' if blob=='-' else blob)
    validate_snapshot(result);return result

def parse(raw):
    # Keep the raw serial separately. Only the existing CLI lifecycle record
    # shape is removed; no generic errors, process status or command text is hidden.
    text=re.sub(rb'\x1b\[[0-9;?=<>]*[A-Za-z]',b'',raw).replace(b'\r',b'').decode('latin-1')
    text=re.sub(r'(?m)^user: (?:exec pid [0-9]+[^\n]*|frames free [^\n]*|(?:den|git|den-witness|sh|pelt|cat|stat|env|mkdir|cp|ln|chmod|sha256sum|id|readlink|as) pid [^\n]*)\n','',text)
    packets=[]
    pattern=r'(?ms)^DENC_BEGIN ([a-z0-9-]+) (ram|home) ([0-9]+) (standard|minimal)\n(.*?)^DENC_END\n'
    for m in re.finditer(pattern,text):
        content=m[5];sections={}
        tags=['STATUS','OUT','ERR','BEFORE','AFTER']
        for i,tag in enumerate(tags):
            end='DENC_'+tags[i+1] if i+1<len(tags) else r'\Z'
            hit=re.search(r'(?ms)^DENC_'+tag+r'\n(.*?)(?=^'+end+r'\n|\Z)',content)
            assert hit,tag;sections[tag]=hit[1].rstrip('\n')
        packets.append(dict(name=m[1],filesystem=m[2],uid=int(m[3]),profile=m[4],status=int(sections['STATUS']),out=bytes.fromhex(sections['OUT']).decode('latin-1'),err=bytes.fromhex(sections['ERR']).decode('latin-1'),before=parse_snapshot(sections['BEFORE'].splitlines()),after=parse_snapshot(sections['AFTER'].splitlines())))
    return packets

def main():
    raw,source,binary,output,profile,uid=sys.argv[1:];root=Path(output);root.mkdir(parents=True,exist_ok=True)
    data_raw=Path(raw).read_bytes();freeze=json.loads(Path(__file__).with_name('contract-pin.json').read_text());rows=parse(data_raw)
    required={'sample','live-hook','zone','date-display','submodule','submodule-policy','symlink-pull','missing-upload','missing-ssh','merge185'}
    assert len(rows)==2*len(required) and {(r['filesystem'],r['name']) for r in rows}=={(fs,n) for fs in ('ram','home') for n in required}
    assert all(r['uid']==int(uid) and r['profile']==profile for r in rows)
    meta=re.findall(rb'DENC_META ([0-9]+) (standard|minimal) ([0-9a-f]{64}) localtime=([01]) zoneinfo=([01])\r?\n',data_raw)
    assert len(meta)==1 and int(meta[0][0])==int(uid) and meta[0][1].decode()==profile and meta[0][2].decode()==binary
    if profile=='minimal':assert meta[0][3:]==(b'0',b'0'),'minimal fixture still has zone data'
    assert data_raw.count(b'DENC_DONE '+uid.encode()+b' '+profile.encode())==1,'contract script did not finish'
    version=re.findall(rb'(?m)^DENC_VERSION ([^\r\n]+)\r?$',data_raw)
    alias=re.findall(rb'(?m)^DENC_ALIAS ([^\r\n]+)\r?$',data_raw)
    identity=source==freeze['target'] and version==[freeze['version_lines'].get(source,'unrecognised').encode()] and alias==[b'den']
    results=[];failed=0 if identity else 1
    print(('PASS' if identity else 'FAIL')+' DEN-shipped-source-and-alias source='+source,flush=True)
    labels={'sample':'commit-disabled-sample-hook','zone':'local-zone-without-zone-db','date-display':'date-render-without-zone-db','live-hook':'live-hook-still-refused','submodule':'submodule-read-and-clone','submodule-policy':'submodule-file-policy','symlink-pull':'pull-symlink','missing-upload':'missing-upload-helper','missing-ssh':'missing-ssh','merge185':'MERGE-185'}
    for i,r in enumerate(rows):
        r.update(source=source,merge_policy=freeze['merge185']);v=judge(r);failed|=v['suite_exit'];results.append(dict(row=r['name'],filesystem=r['filesystem'],**v))
        label=r['name']+'-'+r['filesystem']+'-uid'+str(uid)+'-'+profile
        print(v['kind']+' DEN-'+labels[r['name']]+' raw_exit='+str(v['raw_exit'])+' '+label+' '+v['reason'],flush=True)
        (root/(label+'.actual.exit')).write_text(str(v['raw_exit'])+'\n')
    result=dict(source=source,binary_sha256=binary,identity_pass=identity,serial_sha256=hashlib.sha256(data_raw).hexdigest(),profile=profile,uid=int(uid),results=results)
    (root/'contract.result.json').write_text(json.dumps(result,indent=2)+'\n');return int(bool(failed))

if __name__=='__main__':raise SystemExit(main())
