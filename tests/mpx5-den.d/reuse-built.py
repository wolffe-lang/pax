#!/usr/bin/env python3
"""Explicit prepared-input reuse; canonical CI still builds all four times."""
from pathlib import Path
import hashlib,re,shutil,subprocess,sys
source,dest,pin=map(Path,sys.argv[1:]);text=pin.read_text();rev=re.search(r'(?m)^DEN_REV=([0-9a-f]{40})$',text)[1]
lines=(source/'source.txt').read_text().splitlines();assert lines[0]=='den '+rev and 'builds 4 identical; checkouts 2' in lines
name,sha,size=(source/'sums.txt').read_text().split();assert name=='den' and len(sha)==64
b=source/'den';assert b.stat().st_size==int(size) and hashlib.sha256(b.read_bytes()).hexdigest()==sha
h=subprocess.check_output(['readelf','-hW',str(b)],text=True);assert re.search(r'Type:\s+EXEC',h)
assert 'INTERP' not in subprocess.check_output(['readelf','-lW',str(b)],text=True)
app=subprocess.check_output([str(b),'--version'],text=True).strip();assert 'application '+app in lines
dest.mkdir(parents=True,exist_ok=True)
for n in ['den','sums.txt','source.txt']:shutil.copy2(source/n,dest/n)
print('reuse explicit four-build input source='+rev+' sha256='+sha,flush=True)
