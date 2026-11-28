"""Independent bounded Git loose/PACK-v2/v3 + index-v2 object reader for fixtures."""
from pathlib import PurePosixPath
import hashlib,re,struct,zlib

MAX_OBJECT=2*1024*1024
MAX_TOTAL=8*1024*1024
MAX_COUNT=128
KINDS={1:'commit',2:'tree',3:'blob',4:'tag'}

def file(snapshot,path):
    value=snapshot[path];assert value['kind']=='F'
    b=bytes.fromhex(value['data']);assert len(b)<=MAX_OBJECT
    return b

def canonical(kind,body):return kind.encode()+b' '+str(len(body)).encode()+b'\0'+body

def delta(base,instructions):
    pos=0
    def number():
        nonlocal pos
        value=shift=0
        for _ in range(10):
            c=instructions[pos];pos+=1;value|=(c&127)<<shift
            if not c&128:return value
            shift+=7
        raise AssertionError('delta integer too long')
    assert number()==len(base)
    size=number();assert size<=MAX_OBJECT
    out=bytearray()
    while pos<len(instructions):
        op=instructions[pos];pos+=1
        if op&128:
            offset=length=0
            for i in range(4):
                if op&(1<<i):offset|=instructions[pos]<<(8*i);pos+=1
            for i in range(3):
                if op&(16<<i):length|=instructions[pos]<<(8*i);pos+=1
            if length==0:length=65536
            assert offset+length<=len(base) and len(out)+length<=size
            out.extend(base[offset:offset+length])
        else:
            assert op and pos+op<=len(instructions) and len(out)+op<=size
            out.extend(instructions[pos:pos+op]);pos+=op
    assert len(out)==size
    return bytes(out)

def object_body(snapshot,oid,kind,prefix='.git'):
    assert re.fullmatch('[0-9a-f]{40}',oid) and kind in KINDS.values()
    p=PurePosixPath(prefix);assert not p.is_absolute() and '..' not in p.parts
    def loose(want):
        path=prefix+'/objects/'+want[:2]+'/'+want[2:]
        if path not in snapshot:return None
        d=zlib.decompressobj();raw=d.decompress(file(snapshot,path),MAX_OBJECT+128)
        assert d.eof and not d.unused_data and not d.unconsumed_tail
        header,body=raw.split(b'\0',1);name=header.split(b' ')[0].decode()
        assert name in KINDS.values() and len(body)<=MAX_OBJECT and raw==canonical(name,body)
        assert hashlib.sha1(raw).hexdigest()==want
        return name,body
    direct=loose(oid)
    if direct is not None:
        assert direct[0]==kind;return direct[1]
    entries={};by_oid={}
    paths=sorted(n for n in snapshot if n.startswith(prefix+'/objects/pack/') and n.endswith('.pack'))
    assert len(paths)<=16
    for path in paths:
        pack=file(snapshot,path);assert len(pack)>=32 and pack[:4]==b'PACK'
        version,count=struct.unpack('>II',pack[4:12]);assert version in (2,3) and 0<count<=MAX_COUNT
        checksum=hashlib.sha1(pack[:-20]).digest();assert checksum==pack[-20:]
        assert path.rsplit('/',1)[1]=='pack-'+checksum.hex()+'.pack'
        idx=file(snapshot,path[:-5]+'.idx');assert idx[:8]==b'\xfftOc\0\0\0\2'
        assert len(idx)>=1072 and hashlib.sha1(idx[:-20]).digest()==idx[-20:] and idx[-40:-20]==checksum
        fanout=struct.unpack('>256I',idx[8:1032]);assert fanout[-1]==count
        ids=[idx[1032+20*i:1052+20*i] for i in range(count)];assert ids==sorted(set(ids))
        assert fanout==tuple(sum(o[0]<=i for o in ids) for i in range(256))
        crcs=[struct.unpack_from('>I',idx,1032+20*count+4*i)[0] for i in range(count)]
        words=[struct.unpack_from('>I',idx,1032+24*count+4*i)[0] for i in range(count)]
        large=sum(w>>31 for w in words);assert len(idx)==1032+28*count+8*large+40
        offsets=[];used=set()
        for word in words:
            if word&0x80000000:
                i=word&0x7fffffff;assert i<large;used.add(i)
                word=struct.unpack_from('>Q',idx,1032+28*count+8*i)[0]
            offsets.append(word)
        assert used==set(range(large)) and len(set(offsets))==count
        wanted=dict(zip(offsets,zip(ids,crcs)));pos=12
        for _ in range(count):
            start=pos;assert start in wanted
            c=pack[pos];pos+=1;typ=(c>>4)&7;size=c&15;shift=4
            for _ in range(10):
                if not c&128:break
                c=pack[pos];pos+=1;size|=(c&127)<<shift;shift+=7
            else:raise AssertionError('object integer too long')
            assert typ in (1,2,3,4,6,7) and size<=MAX_OBJECT
            base=None
            if typ==6:
                c=pack[pos];pos+=1;distance=c&127
                for _ in range(10):
                    if not c&128:break
                    c=pack[pos];pos+=1;distance=((distance+1)<<7)+(c&127)
                else:raise AssertionError('offset integer too long')
                assert 0<distance<=start-12;base=(path,start-distance)
            elif typ==7:
                assert pos+20<=len(pack)-20;base=pack[pos:pos+20].hex();pos+=20
            d=zlib.decompressobj();body=d.decompress(memoryview(pack)[pos:-20],MAX_OBJECT+1)
            assert d.eof and not d.unconsumed_tail and len(body)==size
            pos=len(pack)-20-len(d.unused_data);assert start<pos<=len(pack)-20
            want,crc=wanted[start];assert zlib.crc32(memoryview(pack)[start:pos])&0xffffffff==crc
            key=(path,start);entries[key]=(want.hex(),typ,body,base);by_oid.setdefault(want.hex(),[]).append(key)
        assert pos==len(pack)-20
    cache={};active=set();total=0
    def find(want,depth):
        value=loose(want)
        if value is not None:return value
        keys=sorted(by_oid[want],key=lambda k:entries[k][1]>=6)
        return resolve(keys[0],depth)
    def resolve(key,depth):
        nonlocal total
        if key in cache:return cache[key]
        assert depth<32 and key not in active
        active.add(key);want,typ,body,base=entries[key]
        if typ in (6,7):
            base_kind,base_body=resolve(base,depth+1) if typ==6 else find(base,depth+1)
            name=base_kind;body=delta(base_body,body)
        else:name=KINDS[typ]
        assert hashlib.sha1(canonical(name,body)).hexdigest()==want
        total+=len(body);assert total<=MAX_TOTAL
        active.remove(key);cache[key]=(name,body);return cache[key]
    # Verify every indexed object, not just the one selected by the caller.
    for key in entries:resolve(key,0)
    value=find(oid,0);assert value[0]==kind
    return value[1]
