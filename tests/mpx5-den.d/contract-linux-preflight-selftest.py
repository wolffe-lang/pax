#!/usr/bin/env python3
"""Drive the real host controller to its first Linux step using a fake engine."""
from pathlib import Path
import hashlib,json,os,shlex,shutil,subprocess,sys,tempfile
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
BASH=shutil.which('bash');SH=shutil.which('sh') or BASH
assert BASH and SH
for status,complete,want in [(0,True,0),(1,True,1),(0,False,1)]:
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);repo=p/'repo';(repo/'tests').mkdir(parents=True);(repo/'tools').mkdir();(repo/'user/console').mkdir(parents=True)
        shutil.copyfile(ROOT/'tests/mpx5-den',repo/'tests/mpx5-den')
        shutil.copytree(HERE,repo/'tests/mpx5-den.d')
        shutil.copyfile(ROOT/'tools/lib.sh',repo/'tools/lib.sh')
        shutil.copyfile(ROOT/'user/console/den.keys',repo/'user/console/den.keys')
        shutil.copyfile(ROOT/'user/console/den-remote.keys',repo/'user/console/den-remote.keys')
        (repo/'.github/workflows').mkdir(parents=True)
        shutil.copyfile(ROOT/'.github/workflows/ci.yml',repo/'.github/workflows/ci.yml')
        tools=p/'tools';tools.mkdir()
        # The preflight only checks readelf's presence. Any actual use is a bug.
        q=tools/'readelf';q.write_text('#!'+sys.executable+'\nraise SystemExit("unexpected ELF execution")\n');q.chmod(0o755)
        engine=repo/'tools/linux-tree'
        engine.write_text('#!'+sys.executable+'\nfrom pathlib import Path\nimport json,os,sys\na=sys.argv[1:];Path(os.environ["CALLS"]).write_text(json.dumps(a))\np=Path(a[a.index("--")-1]);p.write_text("den-session-begin\\nden fixture\\n'+('den-session-end\\n' if complete else '')+'");p.with_name(p.name+".rc").write_text("0\\n")\nraise SystemExit('+str(status)+')\n')
        engine.chmod(0o755)
        images=p/'images';images.mkdir();build=p/'build'
        env=dict(os.environ,PATH=str(tools)+os.pathsep+os.environ['PATH'],TMPDIR=td,HOME=td,SHELL=SH,PAX_BUILD=str(build),CALLS=str(p/'calls'),PAX_ENGINE='/unused-stand-in')
        x=subprocess.run([BASH,str(repo/'tests/mpx5-den'),'--only','linux-preflight','--images',str(images)],env=env,capture_output=True,text=True)
        assert (x.returncode!=0)==(want!=0),(status,complete,x.returncode,x.stdout,x.stderr)
        a=json.loads((p/'calls').read_text())
        assert a[a.index('--root')+1]==str(images/'root')
        assert a[a.index('--keys')+1]==str(repo/'user/console/den.keys')
        assert a[a.index('--')+1:]==['/bin/sh','-i','-m']
        assert '--rdev' in a and '--nsproc' in a and a[a.index('--owners')+1]==str(images/'owners')
        assert str(build/'mpx5-den-linux-preflight/den-root.tty') in a
        print('PASS controller-first-Linux-step-status'+str(status)+'-complete'+str(complete),flush=True)
        if status==0 and complete:
            den=images/'den';den.mkdir();(den/'den').write_bytes(b'not executed')
            (den/'source.txt').write_text('den '+('1'*40)+'\napplication den fixture\n')
            (den/'sums.txt').write_text('den '+hashlib.sha256(b'not executed').hexdigest()+' 12\n')
            def producer():
                return subprocess.run([BASH,str(repo/'tests/mpx5-den.d/contract-linux'),str(images),'minimal',str(p/'contract'),'--preflight'],env=env,capture_output=True,text=True)
            x=producer();assert x.returncode==0,(x.stdout,x.stderr)
            a=json.loads((p/'calls').read_text());assert a[a.index('--root')+1]==str(images/'contract-minimal-root') and '--winsize' in a
            print('PASS actual-contract-producer-and-route-first-step',flush=True)
            (den/'source.txt').write_text('den '+('1'*40)+'\napplication wrong version\n')
            assert producer().returncode!=0,'preflight accepted wrong version'
            print('PASS contract-preflight-rejects-wrong-version',flush=True)
            (den/'den').write_bytes(b'tampered')
            assert producer().returncode!=0,'route preflight accepted wrong binary'
            print('PASS route-preflight-rejects-wrong-binary',flush=True)
print('PASS controller preflight stand-ins only; no engine, ELF or compiler execution claimed',flush=True)
