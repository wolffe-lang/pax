#!/usr/bin/env python3
"""Run the real producer controls without system directories in child PATHs."""
from pathlib import Path
import os,runpy,subprocess

HERE=Path(__file__).resolve().parent
real_run=subprocess.run

def fixture_run(*args,**kwargs):
    if 'env' in kwargs:
        env=dict(kwargs['env'])
        scratch=Path(env['TMPDIR']).resolve()
        # A distro-independent reproduction: the host has tools, but the
        # fixture's scrubbed child environment has no /bin or /usr/bin fallback.
        env['PATH']=os.pathsep.join(p for p in env['PATH'].split(os.pathsep)
                                  if p and Path(p).resolve().is_relative_to(scratch))
        kwargs['env']=env
    return real_run(*args,**kwargs)

try:
    subprocess.run=fixture_run
    runpy.run_path(str(HERE/'contract-producer-selftest.py'),run_name='__main__')
finally:
    subprocess.run=real_run
print('PASS den-producer-real-controls-with-no-system-PATH',flush=True)
