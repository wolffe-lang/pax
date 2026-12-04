#!/usr/bin/env python3
"""D32 import DAG for shipped and exact --test-words staged module sets.

This project uses bare `use NAME` imports. Unknown grammar, unresolved or
ambiguous modules fail closed rather than silently approximating D32.
"""
import os,pathlib,re,runpy,shutil,subprocess,sys,tempfile

def graph(root):
 root=pathlib.Path(root);clean=runpy.run_path(str(pathlib.Path(__file__).parents[1]/'mpx6-cpus.d/census.py'))['code_only'];modules={}
 for p in sorted((root/'kernel').rglob('*.lu')):
  name=p.stem
  if name in modules:raise ValueError('ambiguous module '+name)
  modules[name]=(p,clean(p.read_text()))
 edges={}
 for name,(p,text) in modules.items():
  edges[name]=[]
  for no,line in enumerate(text.splitlines(),1):
   if not re.match(r'^\s*use\b',line):continue
   m=re.fullmatch(r'\s*use\s+([A-Za-z_]\w*)\s*',line)
   if not m:raise ValueError('unsupported import grammar '+str(p)+':'+str(no))
   target=m[1]
   if target not in modules:raise ValueError('unresolved import '+name+' -> '+target)
   edges[name].append(target)
 return edges

def cycle(edges):
 done=set();active=[];positions={}
 def visit(node):
  if node in positions:return active[positions[node]:]+[node]
  if node in done:return None
  positions[node]=len(active);active.append(node)
  for target in sorted(edges[node]):
   found=visit(target)
   if found:return found
  active.pop();positions.pop(node);done.add(node)
 for node in sorted(edges):
  found=visit(node)
  if found:return found
 return None

def check(root):
 root=pathlib.Path(root).resolve();rc=0
 try:
  base=graph(root);found=cycle(base)
  print(('FAIL' if found else 'PASS')+' IMPORT-DAG shipped: '+(' -> '.join(found) if found else str(len(base))+' modules; D32 bare-use grammar closed'))
  rc|=bool(found)
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as td:
   stage=pathlib.Path(td)/'staged';stage.mkdir();shutil.copytree(root/'kernel',stage/'kernel')
   for mod in ('testwords','lockled','frameaudit'):
    dst=stage/'kernel'/mod/(mod+'.lu');dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/'tests/mpx6-smp.d'/(mod+'.lu'),dst)
   r=subprocess.run(['git','apply',str(root/'tests/mpx6-smp.d/ledger.patch')],cwd=stage,capture_output=True,text=True,env={**os.environ,'GIT_CEILING_DIRECTORIES':td})
   if r.returncode:raise ValueError('instrumentation patch does not apply: '+r.stderr.strip())
   edges=graph(stage);found=cycle(edges);print(('FAIL' if found else 'PASS')+' IMPORT-DAG instrumented: '+(' -> '.join(found) if found else str(len(edges))+' modules; exact test replacements and ledger.patch'))
   rc|=bool(found)
 except (ValueError,OSError) as e:print('FAIL IMPORT-DAG: '+str(e));return 1
 return int(rc)

def selftest():
 assert not cycle({'tlb':['testwords','mail'],'testwords':['mail'],'mail':[]})
 assert cycle({'tlb':['testwords'],'testwords':['tlb']})==['testwords','tlb','testwords']
 assert cycle({'a':['b'],'b':['c'],'c':['a']})==['a','b','c','a']
 with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as td:
  root=pathlib.Path(td);(root/'kernel/a').mkdir(parents=True);(root/'kernel/b').mkdir();a=root/'kernel/a/a.lu';b=root/'kernel/b/b.lu';b.write_text('fn b() {}\n')
  a.write_text('// use missing\n/* use missing */\nfn a() { let s = "use missing" }\nuse b\n');assert graph(root)=={'a':['b'],'b':[]}
  for bad in ('use missing\n','use b as alias\n'):
   a.write_text(bad)
   try:graph(root)
   except ValueError:pass
   else:raise AssertionError('unsupported/unresolved import accepted')
 print('PASS IMPORT-DAG-SELFTEST: acyclic shared layer, direct/transitive cycles, comments/strings and closed import resolution')

if __name__=='__main__':
 if sys.argv[1:]==['--selftest']:selftest();sys.exit(0)
 sys.exit(check(sys.argv[1]))
