#!/usr/bin/env python3
"""Tiny source-independent Git-format seeds; never read implementation source."""
from pathlib import Path
import hashlib,json,sys,zlib
WHO=b'Den Contract <contract@example.invalid> 1700000000 +0000'
def make(root,files):
    root.mkdir(parents=True);(root/'objects').mkdir();(root/'refs/heads').mkdir(parents=True)
    (root/'HEAD').write_bytes(b'ref: refs/heads/main\n');(root/'config').write_bytes(b'[core]\n\trepositoryformatversion = 0\n\tbare = true\n')
    def obj(kind,body):
        raw=kind.encode()+b' '+str(len(body)).encode()+b'\0'+body;oid=hashlib.sha1(raw).hexdigest();p=root/'objects'/oid[:2];p.mkdir(exist_ok=True);(p/oid[2:]).write_bytes(zlib.compress(raw));return oid
    def tree(entries):return obj('tree',b''.join(mode.encode()+b' '+name.encode()+b'\0'+bytes.fromhex(oid) for name,mode,oid in sorted(entries)))
    def commit(t,message,parent=None):return obj('commit',b'tree '+t.encode()+b'\n'+(b'parent '+parent.encode()+b'\n' if parent else b'')+b'author '+WHO+b'\ncommitter '+WHO+b'\n\n'+message.encode()+b'\n')
    t=tree([(n,m,obj('blob',v)) for n,m,v in files]);first=commit(t,'seed');(root/'refs/heads/main').write_text(first+'\n');return obj,tree,commit,first

def prepare(destination):
    d=Path(destination);d.mkdir()
    _,_,_,child=make(d/'child-src',[('child.txt','100644',b'child payload\n')])
    obj,tree,commit,_=make(d/'parent-src',[])
    modules=obj('blob',b'[submodule "child"]\n\tpath = child\n\turl = ../child-src\n')
    parent=commit(tree([('.gitmodules','100644',modules),('child','160000',child)]),'superproject');(d/'parent-src/refs/heads/main').write_text(parent+'\n')
    obj,tree,commit,first=make(d/'symlink-src',[('file.txt','100644',b'sample\n')])
    blob=obj('blob',b'sample\n');link=obj('blob',b'file.txt');target=commit(tree([('file.txt','100644',blob),('link','120000',link)]),'add link',first)
    (d/'symlink-src/target-id').write_text(target+'\n')
    (d/'ids.json').write_text(json.dumps(dict(child=child,parent=parent,initial=first,target=target),sort_keys=True)+'\n')
    print('prepared canonical loose-object seeds',flush=True)

if __name__=='__main__':prepare(sys.argv[1])
